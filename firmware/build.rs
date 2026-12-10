use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    // Standard (`boot`): appen ligger etter embassy-boot-bootloaderen (0x0D000).
    // `--no-default-features`: hele flashen fra 0x0 (SWD uten bootloader).
    let memory = if env::var_os("CARGO_FEATURE_BOOT").is_some() { "memory-boot.x" } else { "memory-swd.x" };
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    fs::copy(memory, out.join("memory.x")).unwrap();
    println!("cargo::rustc-link-search={}", out.display());
    println!("cargo::rerun-if-changed=memory-swd.x");
    println!("cargo::rerun-if-changed=memory-boot.x");

    println!("cargo::rustc-link-arg-bins=--nmagic");
    println!("cargo::rustc-link-arg-bins=-Tlink.x");
    println!("cargo::rustc-link-arg-bins=-Tdefmt.x");
}
