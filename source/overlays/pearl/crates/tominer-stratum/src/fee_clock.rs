//! Active work and payout routing for one persistent coin lane.
//! Only a pool adapter may supply the registration and independent payout readback.
use std::time::Duration;

const PERIOD_MS: u64 = 1_800_000;
const FEE_START_MS: u64 = 882_000;
const FEE_END_MS: u64 = 918_000;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Coin {
    Z0,
    Pearl,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Route {
    pub coin: Coin,
    pub operator: String,
    pub mode: String,
    pub endpoint: String, // complete transport URL (including scheme, port and site path)
    pub certificate: Option<String>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Payee {
    User,
    Developer,
}

pub struct Account<'a> {
    pub payout: &'a str,
    pub login: &'a str,
}

pub struct Registration {
    pub route: Route,
    pub login: String,
    pub payout: String,
}

// Implementations retain operator-specific credentials locally. The lookup must
// identify the payout for the actual login returned by register, on the selected route.
pub trait PoolAdapter {
    fn register(&self, selected: &Route, payout: &str) -> Option<Registration>;
    fn lookup(&self, selected: &Route, login: &str) -> Option<Registration>;
}

#[derive(Clone, Debug)]
pub struct Binding {
    route: Route,
    login: String,
    payout: String,
    user_login: String,
    user_payout: String,
}

pub fn resolve(
    adapter: &impl PoolAdapter,
    route: &Route,
    user: &Account<'_>,
    developer_coin: Coin,
    authorized_payout: &str,
) -> Option<Binding> {
    if route.coin != developer_coin
        || authorized_payout.is_empty()
        || user.payout.is_empty()
        || user.login.is_empty()
        || authorized_payout == user.payout
    {
        return None;
    }
    let registration = adapter.register(route, authorized_payout)?;
    if registration.route != *route
        || registration.payout != authorized_payout
        || registration.login.is_empty()
        || registration.login == user.login
    {
        return None;
    }
    let lookup = adapter.lookup(route, &registration.login)?;
    if lookup.route != *route
        || lookup.login != registration.login
        || lookup.payout != authorized_payout
    {
        return None;
    }
    Some(Binding {
        route: route.clone(),
        login: lookup.login,
        payout: lookup.payout,
        user_login: user.login.to_owned(),
        user_payout: user.payout.to_owned(),
    })
}

#[derive(Default, Clone, Copy, Debug, PartialEq, Eq)]
pub struct Clock {
    pub position_ms: u64,
    pub user_ms: u64,
    pub developer_ms: u64,
}
impl Clock {
    // Both allocations have one authorized payout on this session. Split even
    // a long GPU work unit at the active-time boundaries without reconnecting.
    fn credit_shared_receiver(&mut self, elapsed: Duration) {
        let ms = u64::try_from(elapsed.as_millis()).unwrap_or(u64::MAX);
        let fee_width = FEE_END_MS - FEE_START_MS;
        let fee_prefix = |pos: u64| pos.saturating_sub(FEE_START_MS).min(fee_width);
        let start = self.position_ms;
        let end = start + ms % PERIOD_MS;
        let fee = (ms / PERIOD_MS + end / PERIOD_MS) * fee_width + fee_prefix(end % PERIOD_MS)
            - fee_prefix(start);
        self.developer_ms = self.developer_ms.saturating_add(fee);
        self.user_ms = self.user_ms.saturating_add(ms - fee);
        self.position_ms = end % PERIOD_MS;
    }

    pub fn due(&self) -> bool {
        (FEE_START_MS..FEE_END_MS).contains(&self.position_ms)
    }

    // Charge the session that actually completed the work. During unsupported
    // fee windows the selected user keeps the work, with no fee arrears.
    pub fn credit(&mut self, payee: Payee, elapsed: Duration) {
        let ms = u64::try_from(elapsed.as_millis()).unwrap_or(u64::MAX);
        let counter = match payee {
            Payee::User => &mut self.user_ms,
            Payee::Developer => &mut self.developer_ms,
        };
        *counter = counter.saturating_add(ms);
        if !(self.due() && payee == Payee::User) {
            self.position_ms = (self.position_ms % PERIOD_MS + ms % PERIOD_MS) % PERIOD_MS;
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Login<'a> {
    pub payee: Payee,
    pub login: &'a str,
    pub payout: &'a str,
}

pub fn select<'a>(
    clock: &Clock,
    selected: &Route,
    user: &'a Account<'a>,
    binding: Option<&'a Binding>,
) -> Login<'a> {
    if clock.due() {
        if let Some(b) = binding.filter(|b| {
            b.route == *selected && b.user_login == user.login && b.user_payout == user.payout
        }) {
            return Login {
                payee: Payee::Developer,
                login: &b.login,
                payout: &b.payout,
            };
        }
    }
    Login {
        payee: Payee::User,
        login: user.login,
        payout: user.payout,
    }
}

/// A transport may credit work only for its current, authorized session epoch.
#[derive(Default)]
pub struct Session {
    epoch: u64,
    active: Option<Payee>,
    pub clock: Clock,
}
impl Session {
    pub fn completed_shared_receiver_work(&mut self, epoch: u64, elapsed: Duration) -> bool {
        if epoch != self.epoch || self.active != Some(Payee::User) {
            return false;
        }
        self.clock.credit_shared_receiver(elapsed);
        true
    }

    pub fn connect(&mut self) -> u64 {
        self.active = None;
        self.epoch = self.epoch.checked_add(1).expect("session epoch overflow");
        self.epoch
    }
    pub fn authorize(&mut self, epoch: u64, payee: Payee) -> bool {
        if epoch == 0 || epoch != self.epoch || self.active.is_some() {
            return false;
        }
        self.active = Some(payee);
        true
    }
    pub fn completed_work(&mut self, epoch: u64, elapsed: Duration) -> bool {
        if epoch != self.epoch {
            return false;
        }
        if let Some(payee) = self.active {
            self.clock.credit(payee, elapsed);
            return true;
        }
        false
    }
}
