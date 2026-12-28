//! Hit testing for the dashboard's printed controls.
use crossterm::event::KeyCode;

pub(crate) fn hit(line: &str, column: usize) -> Option<KeyCode> {
    use KeyCode::{Char, Esc, Left, Right};
    let buttons: &[(&str, KeyCode)] = match line.trim_start() {
        l if l.starts_with("S Stats |") => &[
            ("S Stats", Char('s')),
            ("P Pool", Char('p')),
            ("L Log", Char('l')),
            ("C Color", Char('c')),
            ("Space Log Pause", Char(' ')),
            ("H Help", Char('h')),
            ("R Restart", Char('r')),
            ("Q Quit", Char('q')),
        ],
        l if l.starts_with("D Extended GPU Info |") => &[
            ("D Extended GPU Info", Char('d')),
            ("G Graphs", Char('g')),
            ("I System Info", Char('i')),
            ("E Export", Char('e')),
        ],
        l if l.starts_with("← Previous GPU") => &[
            ("← Previous GPU", Left),
            ("→ Next GPU", Right),
            ("D / Esc Return", Esc),
        ],
        "S / Esc return" => &[("S / Esc return", Esc)],
        "E export report | Esc return" => &[("E export report", Char('e')), ("Esc return", Esc)],
        "Restart? Y / N" | "Quit? Y / N" => &[("Y", Char('y')), ("N", Char('n'))],
        _ => return None,
    };
    for (label, action) in buttons {
        if let Some((prefix, _)) = line.split_once(label) {
            let start = prefix.chars().count();
            if (start..start + label.chars().count()).contains(&column) {
                return Some(*action);
            }
        }
    }
    None
}
