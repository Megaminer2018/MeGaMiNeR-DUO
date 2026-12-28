//! Same-endpoint developer sessions for a single PRL wallet-mode lane.
use crate::fee_clock::{Clock, Payee};
use crate::SessionConfig;
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tominer_core::protocol::{PoolIdentity, PoolUri};

static WORK: Mutex<(Option<u64>, Duration)> = Mutex::new((None, Duration::ZERO));
pub fn completed(generation: u64, elapsed: Duration) {
    let mut work = WORK.lock().unwrap();
    if work.0.is_some_and(|first| generation >= first) {
        work.1 += elapsed;
    }
}

pub(crate) struct Fee {
    pub developer: bool,
    clock: Clock,
    file: PathBuf,
    login: PoolIdentity,
    retry: Option<Instant>,
    saved: Instant,
    fraction: Duration,
}

impl Fee {
    pub fn open(uri: &PoolUri, identity: &PoolIdentity, password: &str) -> Option<Self> {
        // Wallet-logins documented by these operators accept a PRL payout directly.
        // Other hostnames and exchange/account logins still run the ordinary user lane.
        let host = uri.host.to_ascii_lowercase();
        let documented = [
            "jetskipool.ai",
            "kryptex.network",
            "herominers.com",
            "luckypool.io",
            "2miners.com",
            "pearlfortune.org",
            "suprnova.cc",
            "rabidmining.com",
            "pearlhash.io",
            "peryn.ai",
            "c3pool.org",
            "minerlab.io",
            "aethelblock.com",
            "skypool.org",
        ];
        let direct_host = documented
            .iter()
            .any(|domain| host == *domain || host.ends_with(&format!(".{domain}")));
        if !direct_host && !(cfg!(test) && host == "127.0.0.1") {
            return None;
        }
        let user = &identity.raw_user;
        let wallet = include_str!(env!("MEGA_PEARL_RECEIVER_FILE")).trim();
        let direct = |s: &str| {
            s.starts_with("prl1")
                && s.len() >= 40
                && s.bytes()
                    .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit())
        };
        if !direct(user) || !direct(wallet) || !matches!(password, "" | "x") {
            return None;
        }
        let key = blake3::hash(
            format!("{}\0{}\0{}", uri.display_url(), user, identity.wire_worker).as_bytes(),
        );
        let suffix = &key.to_hex().to_string()[..16];
        let state = std::env::var_os("XDG_STATE_HOME")
            .map(PathBuf::from)
            .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".local/state")))?;
        let dir = state.join("mega-pearl");
        let file = dir.join(format!("{suffix}.clock"));
        let clock = (|| {
            std::fs::create_dir_all(dir).ok()?;
            let raw = match std::fs::read(&file) {
                Ok(raw) => raw,
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Some(Clock::default()),
                Err(_) => return None,
            };
            let [position_ms, user_ms, developer_ms]: [u64; 3] =
                serde_json::from_slice(&raw).ok()?;
            (position_ms < 1_800_000).then_some(Clock {
                position_ms,
                user_ms,
                developer_ms,
            })
        })()?;
        let login = PoolIdentity::resolve(wallet, Some(&format!("mmfee-{suffix}"))).ok()?;
        Some(Self {
            developer: false,
            clock,
            file,
            login,
            retry: None,
            saved: Instant::now(),
            fraction: Duration::ZERO,
        })
    }
    pub fn due(&self) -> bool {
        self.clock.due() && self.retry.is_none_or(|at| Instant::now() >= at)
    }
    pub fn failed(&mut self) {
        self.retry = Some(Instant::now() + Duration::from_secs(60));
    }
    pub fn configure(&self, cfg: &mut SessionConfig) {
        if self.developer {
            let separate = cfg.identity.effective_wallet == cfg.identity.raw_user
                && !cfg.identity.wire_worker.is_empty();
            cfg.identity = self.login.clone();
            if separate {
                cfg.identity
                    .effective_wallet
                    .clone_from(&cfg.identity.raw_user);
            }
            // Only empty or literal x passwords qualify for direct-wallet fee mode.
            cfg.job_timeout = Duration::from_secs(30);
        }
        cfg.share_writer.send_stales = false;
    }
    pub fn start(&mut self, first: u64) {
        *WORK.lock().unwrap() = (Some(first), Duration::ZERO);
        self.fraction = Duration::ZERO;
    }
    pub fn tick(&mut self, stop: bool) {
        let mut work = WORK.lock().unwrap();
        if stop {
            work.0 = None;
        }
        let elapsed = std::mem::take(&mut work.1) + self.fraction;
        drop(work);
        let ms = Duration::from_millis(elapsed.as_millis() as u64);
        self.fraction = elapsed - ms;
        self.clock.credit(
            if self.developer {
                Payee::Developer
            } else {
                Payee::User
            },
            ms,
        );
        if stop || self.saved.elapsed() >= Duration::from_secs(1) {
            let bytes = serde_json::to_vec(&[
                self.clock.position_ms,
                self.clock.user_ms,
                self.clock.developer_ms,
            ])
            .unwrap();
            let tmp = self
                .file
                .with_extension(format!("{}.tmp", std::process::id()));
            if std::fs::write(&tmp, bytes)
                .and_then(|_| std::fs::rename(tmp, &self.file))
                .is_err()
            {
                tracing::warn!("Pearl fee checkpoint write failed");
            }
            self.saved = Instant::now();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{PoolManager, PoolManagerConfig};
    use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
    use tokio::net::TcpListener;

    #[tokio::test]
    async fn one_endpoint_changes_wallet_only_after_completed_work_and_restores_user() {
        let dir = tempfile::tempdir().unwrap();
        std::env::set_var("XDG_STATE_HOME", dir.path());
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let uri =
            PoolUri::parse(&format!("stratum+tcp://{}", listener.local_addr().unwrap())).unwrap();
        let user = format!("prl1p{}", "q".repeat(58));
        let id = PoolIdentity::resolve(&user, Some("rig")).unwrap();
        assert!(Fee::open(&uri, &id, "private-password").is_none());
        let mut alias = uri.clone();
        alias.host = "jetskipool.ai.unrelated.invalid".into();
        assert!(Fee::open(&alias, &id, "x").is_none());
        let (handle, task) =
            PoolManager::spawn(PoolManagerConfig::new(vec![uri.clone()], id.clone(), "x")).unwrap();
        let mut jobs = handle.job_receiver();
        let phases = [("user", 882_000), ("developer", 36_000), ("user", 0)];
        for (index, (payee, active_ms)) in phases.into_iter().enumerate() {
            let (stream, _) = tokio::time::timeout(Duration::from_secs(4), listener.accept())
                .await
                .unwrap()
                .unwrap();
            let (read, mut write) = stream.into_split();
            let mut reader = BufReader::new(read);
            let mut line = String::new();
            reader.read_line(&mut line).await.unwrap();
            let auth: serde_json::Value = serde_json::from_str(&line).unwrap();
            let params = &auth["params"];
            if payee == "developer" {
                assert!(params["worker"].as_str().unwrap().starts_with("mmfee-"));
                assert!(params["wallet"]
                    .as_str()
                    .unwrap()
                    .starts_with(include_str!(env!("MEGA_PEARL_RECEIVER_FILE")).trim()));
            } else {
                assert_eq!(params["wallet"], format!("{user}.rig"));
            }
            let reply = serde_json::json!({"id":auth["id"],"result":true,"error":null});
            let job = serde_json::json!({"id":null,"method":"mining.notify","params":{
                "job_id":index.to_string(),"header":"42".repeat(76),"target":"ff".repeat(32),"clean_jobs":true}});
            write
                .write_all(format!("{reply}\n{job}\n").as_bytes())
                .await
                .unwrap();
            let gen = tokio::time::timeout(Duration::from_secs(2), async {
                loop {
                    jobs.changed().await.unwrap();
                    if let Some(job) = jobs.borrow().as_ref() {
                        if job.job_id == index.to_string() {
                            return job.job_generation;
                        }
                    }
                }
            })
            .await
            .unwrap();
            completed(gen - 1, Duration::from_secs(600));
            completed(gen, Duration::from_millis(active_ms));
            if active_ms == 0 {
                handle.shutdown(Duration::ZERO);
            }
            let mut rest = String::new();
            tokio::time::timeout(Duration::from_secs(4), reader.read_line(&mut rest))
                .await
                .unwrap()
                .unwrap();
        }
        task.await.unwrap();
        let restored = Fee::open(&uri, &id, "x").unwrap();
        assert_eq!(
            (restored.clock.user_ms, restored.clock.developer_ms),
            (882_000, 36_000)
        );
    }
}
