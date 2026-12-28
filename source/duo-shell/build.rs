use std::{env, fs, path::PathBuf, process::Command};

fn main() {
    let source = PathBuf::from(
        env::var_os("Z0_RENDERER_SOURCE")
            .expect("set Z0_RENDERER_SOURCE to the verified Z0 source checkout"),
    );
    let ui = source.join("src/miner/ui.rs");
    let monitor = source.join("src/miner/monitor.rs");
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    for path in [&ui, &monitor] {
        println!("cargo:rerun-if-changed={}", path.display());
    }
    println!("cargo:rerun-if-env-changed=Z0_RENDERER_SOURCE");
    println!("cargo:rerun-if-changed=ui.patch");
    let hash = Command::new("git")
        .arg("hash-object")
        .arg(&ui)
        .output()
        .unwrap();
    assert_eq!(
        String::from_utf8_lossy(&hash.stdout).trim(),
        "2457860373ea9eb8d2526e41e4573eea1c0cef00"
    );
    for (name, patch) in [("ui.rs", "ui.patch"), ("banner.rs", "banner.patch")] {
        let upstream = source.join("src/miner").join(name);
        println!("cargo:rerun-if-changed={}", upstream.display());
        println!("cargo:rerun-if-changed={patch}");
        let dest = out.join(name);
        fs::write(&dest, fs::read_to_string(upstream).unwrap().replacen("//!", "//", 1)).unwrap();
        assert!(Command::new("patch").arg("--silent").arg("--fuzz=0").arg(dest)
            .arg(patch).status().unwrap().success());
    }
    let text = fs::read_to_string(monitor).unwrap();
    let start = text.find("pub(super) fn compact_difficulty(").unwrap();
    let end = start + text[start..].find("\n}").unwrap() + 2;
    fs::write(out.join("difficulty.rs"), &text[start..end]).unwrap();
}
