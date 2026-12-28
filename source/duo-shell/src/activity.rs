//! Column layout for native engine events in the DUO activity pane.
#[derive(Default)]
pub(crate) struct Entry<'a> {
    coin: &'a str,
    pool: &'a str,
    event: &'a str,
    payee: &'a str,
    pub(crate) job: &'a str,
    gpu: &'a str,
    latency: &'a str,
    difficulty: &'a str,
    detail: String,
}

impl<'a> Entry<'a> {
    pub(crate) fn parse(line: &'a str) -> Self {
        let mut row = Self {
            event: "INFO",
            detail: line.to_owned(),
            ..Self::default()
        };
        let Some((coin, rest)) = line.split_once(' ') else {
            return row;
        };
        if !matches!(coin, "Z0" | "PEARL") {
            return row;
        }
        let Some((pool, body)) = rest.trim_start().split_once(' ') else {
            return row;
        };
        let body = body.trim();
        row.coin = coin;
        row.pool = pool;
        row.detail = body.to_owned();
        let words: Vec<_> = body.split_whitespace().collect();
        match words.as_slice() {
            ["JOB", job, tail @ ..] if job.starts_with('#') => {
                row.event = "JOB";
                row.job = job;
                row.metrics(tail);
            }
            [event @ ("ACCEPTED" | "REJECTED" | "STALE"), payee, "job", job, "GPU", gpu, tail @ ..]
                if job.starts_with('#') =>
            {
                row.event = event;
                row.payee = if payee.eq_ignore_ascii_case("developer") {
                    "Dev"
                } else {
                    payee
                };
                row.job = job;
                row.gpu = gpu;
                row.metrics(tail);
            }
            _ => {}
        }
        row
    }

    fn metrics(&mut self, mut tail: &[&'a str]) {
        if let [latency, "ms", rest @ ..] = tail {
            self.latency = latency;
            tail = rest;
        }
        if let ["diff" | "Diff" | "difficulty", difficulty, rest @ ..] = tail {
            self.difficulty = difficulty;
            tail = rest;
        }
        self.detail = tail.join(" ");
    }
}

pub(crate) fn columns(width: usize, job_width: usize, row: Option<&Entry<'_>>) -> String {
    let [coin, event, payee, job, gpu, latency, diff, pool, detail] = match row {
        Some(r) => [
            r.coin,
            r.event,
            r.payee,
            r.job,
            r.gpu,
            r.latency,
            r.difficulty,
            r.pool,
            r.detail.as_str(),
        ],
        None => [
            "COIN", "EVENT", "PAYEE", "JOB", "GPU", "MS", "Diff", "POOL", "DETAILS",
        ],
    };
    let mut line = format!("{coin:<5}  {event:<8}  {payee:<5}  {job:>job_width$}  {gpu:>3}");
    if width >= 76 {
        line.push_str(&format!("  {latency:>8}  {diff:>9}"));
    }
    if width >= 110 {
        let pool_width = (width - 89).clamp(12, 40);
        let pool = if pool.chars().count() > pool_width {
            pool.chars().take(pool_width - 1).chain(['…']).collect()
        } else {
            pool.to_owned()
        };
        line.push_str(&format!("  {pool:<pool_width$}"));
    }
    line.push_str("  ");
    line.push_str(detail);
    line
}
