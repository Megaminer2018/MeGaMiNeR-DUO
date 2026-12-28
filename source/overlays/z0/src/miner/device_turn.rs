//! One persistent worker per connection to the private V5 device scheduler.
use std::io::{Read, Write};
use std::os::unix::net::UnixStream;
use std::time::Duration;

pub struct DeviceTurn {
    socket: UnixStream,
    held: bool,
}

impl DeviceTurn {
    pub fn connect(slot: usize) -> Option<Self> {
        let mut path = std::env::var_os("MEGA_DUAL_SOCKET")?;
        if std::env::var_os("MEGA_DUAL_GPU_COUNT").is_some() {
            path.push(format!(".{slot}"));
        }
        let socket = UnixStream::connect(path).unwrap_or_else(|_| Self::fault());
        socket.set_read_timeout(Some(Duration::from_secs(90))).unwrap_or_else(|_| Self::fault());
        socket.set_write_timeout(Some(Duration::from_secs(5))).unwrap_or_else(|_| Self::fault());
        Some(Self { socket, held: false })
    }

    pub fn acquire(&mut self) {
        let mut reply = [0];
        if self.held || self.socket.write_all(b"R").is_err()
            || self.socket.read_exact(&mut reply).is_err() || reply != *b"G" {
            Self::fault();
        }
        self.held = true;
    }

    /// The caller must successfully synchronize the device before sending D.
    pub fn release(&mut self) {
        if !self.held || self.socket.write_all(b"D").is_err() {
            Self::fault();
        }
        self.held = false;
    }

    pub fn fault() -> ! {
        eprintln!("Dual miner stopped: device fence or scheduler connection failed");
        std::process::exit(74)
    }
}

impl Drop for DeviceTurn {
    fn drop(&mut self) {
        if !self.held {
            let _ = self.socket.write_all(b"X");
        }
        // Dropping a held socket without D aborts the trial at the coordinator.
    }
}
