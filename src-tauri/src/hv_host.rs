//! Hunsterverse (1.5.4-hv11): the server address handed to the game.
//!
//! A saved server may hold a host name (`frontier-server.hunsterverse.net`
//! is the Hunsterverse default from hv11). The launcher's own connections
//! resolve names (reqwest, `TcpStream::connect` in sign_server.rs and
//! hv_ping.rs), and the game's old sign-in does too (`inet_addr`, then the
//! name: hvmhfz_re `docs/launcher-client.md`), but nothing documents how the
//! game's entrance connection treats a name. So the launcher resolves it
//! here and gives the game an IPv4 address, as before hv11. If the name
//! does not resolve (or only to IPv6), the game gets the name as it is.

use log::{info, warn};
use std::net::{IpAddr, ToSocketAddrs};

/// The address the game connects to for `host` (an IP or a host name).
pub fn game_host(host: &str) -> String {
    let host = host.trim();
    if host.is_empty() || host.parse::<IpAddr>().is_ok() {
        return host.to_string();
    }
    match (host, 0u16).to_socket_addrs() {
        Ok(addrs) => {
            let addrs: Vec<_> = addrs.collect();
            if let Some(v4) = addrs.iter().find(|a| a.is_ipv4()) {
                let ip = v4.ip().to_string();
                info!("game server address: {host} is {ip}");
                ip
            } else {
                warn!("game server address: {host} has no IPv4 address; the game gets the name");
                host.to_string()
            }
        }
        Err(e) => {
            warn!("game server address: could not look up {host} ({e}); the game gets the name");
            host.to_string()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hv_host_ip_addresses_pass_through() {
        assert_eq!(game_host("129.213.54.221"), "129.213.54.221");
        assert_eq!(game_host(" 10.0.0.5 "), "10.0.0.5");
        assert_eq!(game_host("::1"), "::1");
        assert_eq!(game_host(""), "");
    }

    #[test]
    fn hv_host_names_become_ipv4() {
        assert_eq!(game_host("localhost"), "127.0.0.1");
    }

    #[test]
    fn hv_host_unknown_name_is_kept() {
        // `.invalid` never resolves (RFC 2606).
        assert_eq!(game_host("no-such-host.invalid"), "no-such-host.invalid");
    }
}
