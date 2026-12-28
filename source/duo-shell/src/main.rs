mod activity;
mod controls;
mod banner { include!(concat!(env!("OUT_DIR"), "/banner.rs")); }
mod monitor {
    include!(concat!(env!("OUT_DIR"), "/difficulty.rs"));
}
#[allow(dead_code)]
mod renderer {
    include!(concat!(env!("OUT_DIR"), "/ui.rs"));

    pub fn run() -> io::Result<()> {
        use std::io::{BufRead, BufReader};
        let (tx, rx) = mpsc::sync_channel(512);
        let input: Box<dyn BufRead + Send> = match env::args().nth(2) {
            Some(fd) => {
                let fd: u32 = fd.parse().map_err(|_| io::Error::new(io::ErrorKind::InvalidInput, "invalid telemetry fd"))?;
                Box::new(BufReader::new(fs::File::open(format!("/proc/self/fd/{fd}"))?))
            }
            None => Box::new(BufReader::new(io::stdin())),
        };
        std::thread::spawn(move || {
            for line in input.lines().map_while(Result::ok) {
                let Ok(packet) = serde_json::from_str::<V>(&line) else {
                    continue;
                };
                let message = if let Some(event) = packet["event"].as_array() {
                    let [stamp, text] = event.as_slice() else {
                        continue;
                    };
                    Message::Event(
                        show(stamp),
                        text.as_str()
                            .unwrap_or_default()
                            .chars()
                            .filter(|c| !c.is_control())
                            .take(512)
                            .collect(),
                    )
                } else {
                    Message::Stats(packet)
                };
                if tx.send(message).is_err() {
                    break;
                }
            }
            // A closed supervisor pipe must also restore the terminal and retire the UI.
            let _ = signal_hook::low_level::raise(signal_hook::consts::SIGTERM);
        });
        let show_at = (env::args().nth(1).as_deref() == Some("--after-banner"))
            .then(|| Instant::now() + Duration::from_secs(60));
        interactive(&rx, show_at)
    }
}
fn main() -> std::io::Result<()> {
    if std::env::args().nth(1).as_deref() == Some("--banner") {
        return banner::write(&mut std::io::stderr(), banner::terminal_columns(), false, false);
    }
    if std::env::args().nth(1).as_deref() == Some("--clock-name") {
        use std::io::Read;
        let mut key = Vec::new();
        std::io::stdin().take(4096).read_to_end(&mut key)?;
        println!("{}.clock", &blake3::hash(&key).to_hex()[..16]);
        return Ok(());
    }
    renderer::run()
}
