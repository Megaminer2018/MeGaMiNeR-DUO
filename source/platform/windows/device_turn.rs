//! One persistent worker per connection to the private V5 device scheduler.
use std::io::{Read, Write};
#[cfg(unix)]
use std::os::unix::net::UnixStream as Channel;
#[cfg(windows)]
use std::net::{Ipv4Addr, SocketAddr, TcpStream as Channel};
use std::time::Duration;

pub struct DeviceTurn {
    socket: Channel,
    held: bool,
}

impl DeviceTurn {
    pub fn connect(slot: usize) -> Option<Self> {
        #[cfg(unix)]
        let socket = {
            let mut path = std::env::var_os("MEGA_DUAL_SOCKET")?;
            if std::env::var_os("MEGA_DUAL_GPU_COUNT").is_some() {
                path.push(format!(".{slot}"));
            }
            Channel::connect(path).unwrap_or_else(|_| Self::fault())
        };
        #[cfg(windows)]
        let socket = {
            let channels = std::env::var("MEGA_DUAL_CHANNELS").ok()?;
            let (port, token) = channels.split(',').nth(slot)
                .and_then(|entry| entry.split_once(':')).unwrap_or_else(|| Self::fault());
            let port: u16 = port.parse().unwrap_or_else(|_| Self::fault());
            if token.len() != 64 || !token.bytes().all(|byte| byte.is_ascii_hexdigit()) {
                Self::fault();
            }
            let addr = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
            let mut stream = Channel::connect_timeout(&addr, Duration::from_secs(5))
                .unwrap_or_else(|_| Self::fault());
            stream.set_nodelay(true).unwrap_or_else(|_| Self::fault());
            stream.set_write_timeout(Some(Duration::from_secs(5))).unwrap_or_else(|_| Self::fault());
            stream.write_all(token.as_bytes()).unwrap_or_else(|_| Self::fault());
            stream
        };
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
