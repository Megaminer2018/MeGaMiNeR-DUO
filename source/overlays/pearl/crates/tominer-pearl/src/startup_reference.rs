//! CPU reference used only by the fixed specialized-lane startup checks.
use super::{MiningConfiguration, PreparedGpuJob, SelfTestError};
use std::collections::BTreeSet;
use std::sync::Mutex;
use tominer_core::protocol::PearlMiningParams;

type ResultSet = (BTreeSet<(u64, u32, u32)>, usize);

#[derive(PartialEq)]
struct ReferenceInput {
    params: PearlMiningParams,
    config: MiningConfiguration,
    base_fill: i8,
    b_seed: [u8; 32],
    bound: [u32; 8],
    nonce_seeds: Vec<(u64, [u8; 32])>,
    col_range: Option<(u32, u32)>,
}

/// Every card derives its own inputs and compares its own observed GPU hits.
/// Only identical CPU inputs share a reference result during startup.
pub fn compute_cpu_winning_tiles(
    job: &PreparedGpuJob,
    target: &[u8; 32],
    cert_version: u32,
    nonces: &[u64],
    col_range: Option<(u32, u32)>,
) -> Result<ResultSet, SelfTestError> {
    let mut nonce_seeds = Vec::with_capacity(nonces.len());
    for &nonce in nonces {
        nonce_seeds.push((nonce, job.compute_nonce_seed(nonce, cert_version)?));
    }
    let input = ReferenceInput {
        params: job.params,
        config: job.config,
        base_fill: job.base_fill,
        b_seed: job.b_noise_seed,
        bound: crate::penalized_target_bound_le(target, &job.config)
            .ok_or_else(|| SelfTestError::InvalidGeometry("selftest bound overflow".into()))?,
        nonce_seeds,
        col_range,
    };
    // Computing under the lock avoids eight cold workers doing the same scan.
    // This is host-only work. All callers have released their device grant.
    static REFERENCES: Mutex<Vec<(ReferenceInput, ResultSet)>> = Mutex::new(Vec::new());
    let mut entries = REFERENCES.lock().unwrap();
    if let Some((_, result)) = entries.iter().find(|(key, _)| *key == input) {
        return Ok(result.clone());
    }
    let result = scan(&input);
    if entries.len() < 16 {
        entries.push((input, result.clone()));
    }
    Ok(result)
}

fn scan(input: &ReferenceInput) -> ResultSet {
    let p = input.params;
    let row_offsets = input.config.rows_pattern.valid_offsets_in(p.search_m());
    let col_offsets: Vec<u32> = input
        .config
        .cols_pattern
        .valid_offsets_in(p.n)
        .into_iter()
        .filter(|&c| {
            input
                .col_range
                .map(|(lo, hi)| c >= lo && c < hi)
                .unwrap_or(true)
        })
        .collect();
    let row_rel = input.config.rows_pattern.to_list();
    let col_rel = input.config.cols_pattern.to_list();
    let tile_h = row_rel.len();
    let tile_w = col_rel.len();
    let all_rows: Vec<usize> = (0..p.search_m() as usize).collect();
    let all_cols: Vec<usize> = (0..p.n as usize).collect();
    let bf = input.base_fill as i32;
    let mut dot_slice = vec![0i32; tile_h * tile_w];
    let mut cpu_hits = std::collections::BTreeSet::<(u64, u32, u32)>::new();
    let mut noise_b_cached: Option<Vec<Vec<i8>>> = None;

    for &(nonce, a_seed) in &input.nonce_seeds {
        let (noise_a, noise_b_t) = crate::compute_noise_for_indices(
            p.k as usize,
            p.rank as usize,
            (input.b_seed, a_seed),
            &all_rows,
            &all_cols,
        );
        let nb = noise_b_cached.get_or_insert(noise_b_t);
        for &r_off in &row_offsets {
            for &c_off in &col_offsets {
                dot_slice.fill(0);
                let mut jp = [0u32; 16];
                for slice in 0..(p.k as usize / 128) {
                    let l0 = slice * 128;
                    let l1 = l0 + 128;
                    let mut xored = 0u32;
                    for (u, &dr) in row_rel.iter().enumerate() {
                        let ra = &noise_a[(r_off + dr) as usize][l0..l1];
                        for (v, &dc) in col_rel.iter().enumerate() {
                            let rb = &nb[(c_off + dc) as usize][l0..l1];
                            let mut acc = dot_slice[u * tile_w + v];
                            for idx in 0..128 {
                                let va = (ra[idx] as i32) + bf;
                                let vb = (rb[idx] as i32) + bf;
                                acc = acc.wrapping_add(va * vb);
                            }
                            dot_slice[u * tile_w + v] = acc;
                            xored ^= acc as u32;
                        }
                    }
                    let tid = slice & 15;
                    jp[tid] = jp[tid].rotate_left(13) ^ xored;
                }
                let h = crate::compute_jackpot_hash(&jp, &a_seed);
                if crate::meets_bound_le(&h, &input.bound) {
                    cpu_hits.insert((nonce, r_off, c_off));
                }
            }
        }
    }

    let tiles_checked = input.nonce_seeds.len() * row_offsets.len() * col_offsets.len();
    (cpu_hits, tiles_checked)
}
