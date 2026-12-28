# Pearl pool requirements for Mega-Duo v1.0.17

Reviewed December 26, 2026. A flight sheet can supply a custom host, port, transport, wallet or pool-issued login, worker and password. A compatible login still requires a matching Stratum dialect, proof encoding and current job format. The rows below describe published setup requirements. Pool acceptance with this release requires a matching share acknowledgment.

| Operator | Example route or selection | Login and compatibility | Source |
|---|---|---|---|
| JetSki / PearlSki | Canada TCP `ca.pearlski.jetskipool.ai:6970` | Pearl wallet and worker. The client sends separate v2 fields. The saved Canada profile used an empty password. | [JetSki setup](https://pearl.jetskipool.ai/get-started) |
| Kryptex | `prl.kryptex.network:7048` TCP or 8048 TLS | PRL address and worker for native payouts. Kryptex also accepts account-based exchange payouts. Solo uses its own login prefix. | [Kryptex guide](https://pool.kryptex.com/articles/how-to-mine-pearl-en) |
| Pearl Fortune | `global.pearlfortune.org:443` TLS | Native PRL wallet, optional worker, no password. Use the documented regional endpoint for your rig. | [Operator protocol guide](https://github.com/pearlfortune/pearl-miner/blob/main/docs/pool.md) |
| HeroMiners | `de.pearl.herominers.com:1200` | PRL wallet and rig label. Pick the region and payout mode before copying the login. | [HeroMiners help](https://pearl.herominers.com/help/) |
| LuckyPool | `pearl-eu2.luckypool.io:3360` | GPU difficulty port. Optional merge mining uses a compound PRL+NOCK login. Keep that string intact. | [Operator](https://pearl.luckypool.io/) · [Miner configuration](https://github.com/sp-hash/TeamBlackMiner/blob/main/POOLS.md) |
| Rabid Pearl | `prl.rabidmining.com:9933` for PPLNS, 9934 for solo | Native Taproot PRL address and rig. Rabid's Z0 account and port are separate. | [Rabid Pearl setup](https://pool.rabidmining.com/pearl) |
| 2Miners | `us-prl.2miners.com:1818` | Wallet and optional rig name. Use a PRL address for native PRL payouts. The operator also offers other payout currencies. | [2Miners help](https://prl.2miners.com/help) |
| F2Pool | `pearl.f2pool.com:5500` | F2Pool account and worker, payout address in account settings. Operator examples explicitly select F2Pool protocol. This release has no dedicated F2Pool adapter. | [F2Pool setup](https://f2pool.zendesk.com/hc/en-us/articles/59248379419417-How-to-mine-Pearl) |
| K1Pool | `eu.pearl.k1pool.com:3360` | Use the Kr account address and worker. Configure PRL payout in the account. Native wallet developer sessions are unavailable in this mode. | [K1Pool setup](https://vip.k1pool.com/pool/pearl/how-to-start) |
| Peryn | TLS `pool.peryn.ai:3443` | Native PRL wallet and rig, password per the operator's generated mode. Hive example uses x. | [Peryn setup](https://peryn.ai/mine) |
| Pearlhash.io | TCP `pearl-eu-1.pearlhash.io:9000` | V2 named wallet and worker fields, advertised compression. Operator describes self-signed TLS. For TLS the miner requires a trusted certificate. | [Operator protocol](https://pearlhash.io/coins/pearl) |
| Pearlhash.xyz | `pool.pearlhash.xyz:9000`, TLS 9443 | PRL wallet. Operator recommends WildRig and advertises its newer .io service separately. Legacy .xyz protocol compatibility remains unverified. | [Operator](https://pearlhash.xyz/) |
| Suprnova | `prl.suprnova.cc:3373` TCP or 3374 TLS | PRL wallet, optional rig. 3370 is the lower difficulty band. | [Suprnova setup](https://prl.suprnova.cc/StartMining.html) |
| C3Pool | `prl.c3pool.org:3333` | Operator documents PRL wallet and optional compound merge-mining login. Keep payout-mode syntax intact. | [C3Pool](https://pearl.c3pool.org/) |
| Skypool | Select the PRL endpoint in Start mining | Native PRL address or assigned SKYPOOL address for account settlement, plus worker. | [Skypool settlement](https://pool.skypool.org/tutorial/settlement) |
| AethelBlock | Separate PPLNS and solo routes, e.g. `prl-solo.aethelblock.com:3334` | Select Pearl and the intended reward mode in the operator's connection generator. | [AethelBlock guide](https://www.aethelblock.com/pearl/empezar.html?lang=en&mode=pplns) |
| MinerLab | TCP `prl-lab.minerlab.io:6970` | Wallet with rig suffix. | [MinerLab setup](https://amadeus.minerlab.io/pearl) |
| VeinPool | TCP `veinpool.fr:3740` PPLNS or 3742 solo | Wallet and worker, password x. DUO accepts this as a custom user route. | [VeinPool guide](https://veinpool.fr/en/coin/prl) |
| BaikalMine | `pearl-ru2.baikalmine.com:2010` | Published variable difficulty for smaller rigs. Use the operator's current post-fork configuration. DUO wire compatibility is unverified. | [BaikalMine dashboard](https://baikalmine.com/pools/pplns/pearl/dashboard) |
| PearlPool Cloud | Announced TCP `pearlpool.cloud:5566` | Native wallet, no registration. Current service and port unverified. | [Operator announcement](https://hiveon.com/forum/t/pearlpool-cloud-new-pearl-prl-mining-pool-with-0-5-fee-pplns-hiveos-friendly-setup/89033/2) |
| CoinMiners | Historical Pearl service | Located its announcement. A current operator connection profile could not be verified. | [Announcement](https://bitcointalk.org/index.php?topic=5584502) |

Coverage combines a public pool directory, attributed block producers and operator guides. Private pools and unattributed producers cannot be enumerated from these sources. [Pool directory](https://coin-miners.info/coin/pearl) · [Pool attribution](https://pearl-pulse.com/mining)
