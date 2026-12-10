//! Maskinvareuavhengig logikk for nixie-klokka.
//!
//! Alt her er `no_std` og uten avhengighet til nRF-HAL, slik at det kan
//! enhetstestes på PC med `cargo test` fra `core/`-mappa.

#![cfg_attr(not(test), no_std)]

pub mod display;
pub mod hv;
pub mod pi;
pub mod power;
pub mod protocol;
pub mod time;
