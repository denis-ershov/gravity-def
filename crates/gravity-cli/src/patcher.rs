use anyhow::{Context, Result};
use colored::*;
use memmap2::MmapMut;
use std::fs::{self, OpenOptions};
use std::path::{Path, PathBuf};

pub const SIG_INELIGIBLE: &[u8] = b"ineligible";
pub const SIG_INEXIGIBLE: &[u8] = b"inexigible";
pub const SIG_HTTPS_PROXY: &[u8] = b"https_proxy";
pub const SIG_AG_PROXY: &[u8] = b"AG_LS_PROXY";
pub const SIG_LICENSE_REQ: &[u8] = b"license_required";
pub const SIG_LICENXE_REQ: &[u8] = b"licenxe_required";
pub const SIG_LICENSE_CAMEL: &[u8] = b"licenseRequired";
pub const SIG_LICENXE_CAMEL: &[u8] = b"licenxeRequired";

#[derive(Debug, Clone, Default)]
#[allow(dead_code)]
pub struct BinaryStatus {
    pub path: PathBuf,
    pub file_name: String,
    pub ineligible: usize,
    pub inexigible: usize,
    pub https_proxy: usize,
    pub ag_proxy: usize,
    pub is_locked: bool,
}

pub fn find_candidate_binaries(extra_binaries: &[String]) -> Vec<PathBuf> {
    let mut candidates = Vec::new();

    // 0. Явно переданные пути (--binary / AG_BINARY)
    for raw in extra_binaries {
        let trimmed = raw.trim();
        if !trimmed.is_empty() {
            let p = PathBuf::from(trimmed);
            let resolved = fs::canonicalize(&p).unwrap_or(p);
            if resolved.is_file() && !candidates.contains(&resolved) {
                candidates.push(resolved);
            }
        }
    }
    if let Ok(env_bin) = std::env::var("AG_BINARY") {
        for raw in env_bin.split([':', ';']) {
            let trimmed = raw.trim();
            if !trimmed.is_empty() {
                let p = PathBuf::from(trimmed);
                let resolved = fs::canonicalize(&p).unwrap_or(p);
                if resolved.is_file() && !candidates.contains(&resolved) {
                    candidates.push(resolved);
                }
            }
        }
    }

    #[cfg(target_os = "windows")]
    {
        let local_app = std::env::var("LOCALAPPDATA").unwrap_or_default();
        let user_profile = std::env::var("USERPROFILE").unwrap_or_default();

        let static_paths = [
            format!(r"{}\Programs\antigravity\resources\bin\language_server.exe", local_app),
            format!(r"{}\Programs\antigravity\resources\bin\agy.exe", local_app),
            format!(r"{}\Programs\Antigravity IDE\resources\app\extensions\antigravity\bin\language_server_windows_x64.exe", local_app),
            format!(r"{}\Programs\Antigravity IDE\resources\bin\language_server.exe", local_app),
            format!(r"{}\.gemini\bin\agy.exe", user_profile),
            format!(r"{}\.gemini\bin\language_server.exe", user_profile),
            format!(r"{}\.antigravity\bin\agy.exe", user_profile),
            format!(r"{}\.antigravity\bin\language_server.exe", user_profile),
            format!(r"{}\scoop\apps\antigravity\current\resources\bin\language_server.exe", user_profile),
            format!(r"{}\scoop\apps\antigravity\current\resources\bin\agy.exe", user_profile),
        ];

        for p in static_paths {
            if !p.is_empty() {
                let path = PathBuf::from(p);
                if path.is_file() && is_valid_binary_name(&path) && !candidates.contains(&path) {
                    candidates.push(path);
                }
            }
        }
    }

    #[cfg(target_os = "macos")]
    {
        let home = std::env::var("HOME").unwrap_or_default();
        let mac_paths = [
            "/Applications/Antigravity.app/Contents/Resources/bin/language_server".to_string(),
            "/Applications/Antigravity.app/Contents/Resources/bin/agy".to_string(),
            "/Applications/Antigravity IDE.app/Contents/Resources/app/extensions/antigravity/bin/language_server_darwin_arm64".to_string(),
            "/Applications/Antigravity IDE.app/Contents/Resources/app/extensions/antigravity/bin/language_server_darwin_x64".to_string(),
            format!("{}/Applications/Antigravity.app/Contents/Resources/bin/language_server", home),
            format!("{}/Applications/Antigravity.app/Contents/Resources/bin/agy", home),
            format!("{}/.gemini/bin/agy", home),
            format!("{}/.gemini/bin/language_server", home),
            format!("{}/.antigravity/bin/agy", home),
            "/opt/homebrew/bin/agy".to_string(),
            "/usr/local/bin/agy".to_string(),
        ];
        for p in mac_paths {
            let path = PathBuf::from(p);
            let resolved = unwrap_posix_exec_wrapper(&fs::canonicalize(&path).unwrap_or(path));
            if resolved.is_file() && is_valid_binary_name(&resolved) && !candidates.contains(&resolved) {
                candidates.push(resolved);
            }
        }
    }

    #[cfg(target_os = "linux")]
    {
        use std::process::Command;
        let home = std::env::var("HOME").unwrap_or_default();
        let mut linux_paths: Vec<String> = vec![
            format!("{}/.gemini/bin/agy", home),
            format!("{}/.gemini/bin/language_server", home),
            format!("{}/.antigravity/bin/agy", home),
            format!("{}/.antigravity/bin/language_server", home),
            format!("{}/.local/share/antigravity/resources/bin/language_server", home),
            format!("{}/.local/share/antigravity/resources/bin/agy", home),
            "/opt/antigravity/resources/bin/language_server".to_string(),
            "/opt/antigravity/resources/bin/agy".to_string(),
            "/opt/Antigravity/resources/bin/language_server".to_string(),
            "/opt/antigravity-ide/resources/app/extensions/antigravity/bin/language_server_linux_x64".to_string(),
            "/usr/share/antigravity/resources/bin/language_server".to_string(),
            "/usr/lib/antigravity/resources/bin/language_server".to_string(),
            "/usr/local/bin/agy".to_string(),
            "/usr/bin/agy".to_string(),
            // Стандартные пути внутри Docker-контейнеров
            "/data/bin/agy".to_string(),
            "/data/bin/language_server".to_string(),
            "/app/bin/agy".to_string(),
            "/app/bin/language_server".to_string(),
        ];

        // Автообнаружение Docker volumes на хосте (/var/lib/docker/volumes/*/_data/...)
        let docker_vols = Path::new("/var/lib/docker/volumes");
        if let Ok(entries) = fs::read_dir(docker_vols) {
            for entry in entries.flatten() {
                let data_dir = entry.path().join("_data");
                if data_dir.is_dir() {
                    for rel in [
                        "bin/agy",
                        "bin/language_server",
                        ".gemini/bin/agy",
                        ".antigravity/bin/agy",
                        "agy",
                    ] {
                        let cand = data_dir.join(rel);
                        if cand.is_file() {
                            linux_paths.push(cand.to_string_lossy().to_string());
                        }
                    }
                }
            }
        }

        // Автообнаружение серверных установок WSL Remote и Remote-SSH (vezlin1 v3.2.0)
        for remote_root in [
            format!("{}/.antigravity-server", home),
            format!("{}/.antigravity-server-insiders", home),
            format!("{}/.vscode-server/extensions", home),
            format!("{}/.vscode-server-insiders/extensions", home),
        ] {
            let root_path = Path::new(&remote_root);
            if root_path.is_dir() {
                collect_remote_binaries(root_path, 4, &mut linux_paths);
            }
        }

        // Пользовательский путь AG_ROOT (для tar.gz / AppImage)
        if let Ok(custom) = std::env::var("AG_ROOT") {
            let trimmed = custom.trim();
            if !trimmed.is_empty() {
                linux_paths.push(format!("{}/resources/bin/language_server", trimmed));
                linux_paths.push(format!("{}/resources/bin/agy", trimmed));
                linux_paths.push(format!("{}/bin/language_server", trimmed));
                linux_paths.push(format!("{}/bin/agy", trimmed));
            }
        }

        // Поиск через пакетные менеджеры dpkg / rpm
        for (cmd, args) in [
            ("dpkg", vec!["-L", "antigravity", "antigravity-ide"]),
            ("rpm", vec!["-ql", "antigravity", "antigravity-ide"]),
        ] {
            if let Ok(out) = Command::new(cmd).args(&args).output() {
                let text = String::from_utf8_lossy(&out.stdout);
                for line in text.lines() {
                    let l = line.trim();
                    if l.contains("language_server") || l.ends_with("/agy") {
                        linux_paths.push(l.to_string());
                    }
                }
            }
        }

        for p in linux_paths {
            let path = PathBuf::from(p);
            let resolved = unwrap_posix_exec_wrapper(&fs::canonicalize(&path).unwrap_or(path));
            if resolved.is_file() && is_valid_binary_name(&resolved) && !candidates.contains(&resolved) {
                candidates.push(resolved);
            }
        }
    }

    candidates
}

/// Парсит POSIX `#!`-обёртку (например Homebrew Cask `/opt/homebrew/bin/agy`)
/// и возвращает абсолютный путь целевого бинарника из строки `exec ...`.
pub fn parse_posix_exec_wrapper(script: &str) -> Option<PathBuf> {
    let mut lines = script.lines();
    if !lines.next()?.starts_with("#!") {
        return None;
    }
    for line in lines {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let tokens = split_shell_tokens(trimmed);
        if tokens.is_empty() {
            continue;
        }
        let mut idx = 0;
        if tokens[0] == "exec" {
            idx = 1;
            while idx < tokens.len() && tokens[idx].starts_with('-') {
                idx += if tokens[idx] == "-a" { 2 } else { 1 };
            }
        }
        while idx < tokens.len() && tokens[idx].contains('=') && !tokens[idx].starts_with('/') {
            idx += 1;
        }
        if let Some(target) = tokens.get(idx) {
            if target.starts_with('/') {
                return Some(PathBuf::from(target));
            }
        }
    }
    None
}

fn split_shell_tokens(line: &str) -> Vec<String> {
    let mut tokens = Vec::new();
    let mut cur = String::new();
    let mut quote: Option<char> = None;
    let mut chars = line.chars().peekable();
    while let Some(ch) = chars.next() {
        match quote {
            Some('\'') => {
                if ch == '\'' {
                    quote = None;
                } else {
                    cur.push(ch);
                }
            }
            Some('"') => {
                if ch == '"' {
                    quote = None;
                } else if ch == '\\' {
                    if let Some(next_ch) = chars.next() {
                        cur.push(next_ch);
                    }
                } else {
                    cur.push(ch);
                }
            }
            None => match ch {
                '\'' | '"' => quote = Some(ch),
                '\\' => {
                    if let Some(next_ch) = chars.next() {
                        cur.push(next_ch);
                    }
                }
                c if c.is_whitespace() => {
                    if !cur.is_empty() {
                        tokens.push(std::mem::take(&mut cur));
                    }
                }
                '#' if cur.is_empty() => break,
                _ => cur.push(ch),
            },
            Some(_) => unreachable!(),
        }
    }
    if !cur.is_empty() {
        tokens.push(cur);
    }
    tokens
}

#[allow(dead_code)]
fn unwrap_posix_exec_wrapper(path: &Path) -> PathBuf {
    let meta = match fs::metadata(path) {
        Ok(m) if m.is_file() && m.len() <= 65_536 => m,
        _ => return path.to_path_buf(),
    };
    let _ = meta;
    if let Ok(bytes) = fs::read(path) {
        if bytes.starts_with(b"#!") {
            let text = String::from_utf8_lossy(&bytes);
            if let Some(target) = parse_posix_exec_wrapper(&text) {
                if target.is_file() {
                    return fs::canonicalize(&target).unwrap_or(target);
                }
            }
        }
    }
    path.to_path_buf()
}

#[allow(dead_code)]
fn collect_remote_binaries(dir: &Path, depth: usize, out: &mut Vec<String>) {
    if depth == 0 {
        return;
    }
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_file() {
                if is_valid_binary_name(&p) {
                    out.push(p.to_string_lossy().to_string());
                }
            } else if p.is_dir() {
                collect_remote_binaries(&p, depth - 1, out);
            }
        }
    }
}

fn is_valid_binary_name(path: &Path) -> bool {
    let name = path.file_name().unwrap_or_default().to_string_lossy().to_lowercase();
    if name.contains("desktop-rtc") || name.contains("helper") {
        return false;
    }
    name == "agy" || name == "agy.exe" || name == "language_server" || name == "language_server.exe" || name.starts_with("language_server_")
}

#[cfg(target_os = "macos")]
fn resign_macos_if_needed(path: &Path) {
    use std::process::Command;
    let _ = Command::new("xattr").args(["-d", "com.apple.quarantine"]).arg(path).output();
    let _ = Command::new("codesign").args(["--force", "--sign", "-"]).arg(path).output();
    // Переподписываем .app бандл, если файл находится внутри него
    let mut cur = path.parent();
    while let Some(dir) = cur {
        if dir.extension().and_then(|e| e.to_str()) == Some("app") {
            let _ = Command::new("xattr").args(["-dr", "com.apple.quarantine"]).arg(dir).output();
            let _ = Command::new("codesign").args(["--force", "--deep", "--sign", "-"]).arg(dir).output();
            println!("  {} macOS codesign: re-signed bundle {:?}", "[+]".green(), dir.file_name().unwrap_or_default());
            break;
        }
        cur = dir.parent();
    }
}

#[cfg(not(target_os = "macos"))]
fn resign_macos_if_needed(_path: &Path) {}

pub fn inspect_binary(path: &Path) -> Result<BinaryStatus> {
    let file_name = path.file_name().unwrap_or_default().to_string_lossy().to_string();
    let bytes = fs::read(path).with_context(|| format!("Failed to read binary {:?}", path))?;

    let ineligible = count_occurrences(&bytes, SIG_INELIGIBLE);
    let inexigible = count_occurrences(&bytes, SIG_INEXIGIBLE);
    let https_proxy = count_occurrences(&bytes, SIG_HTTPS_PROXY);
    let ag_proxy = count_occurrences(&bytes, SIG_AG_PROXY);

    Ok(BinaryStatus {
        path: path.to_path_buf(),
        file_name,
        ineligible,
        inexigible,
        https_proxy,
        ag_proxy,
        is_locked: false,
    })
}

/// Атомарная замена файла через временный файл в той же директории + rename.
/// На Linux/macOS это позволяет патчить запущенный бинарник (в т.ч. внутри работающего Docker-контейнера)
/// без ошибки ETXTBSY (Text file busy) и без остановки контейнера!
fn atomic_replace_file(path: &Path, new_bytes: &[u8]) -> Result<()> {
    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    let fname = path.file_name().unwrap_or_default().to_string_lossy();
    let tmp_path = parent.join(format!(".{}.agtmp.{}", fname, std::process::id()));

    let orig_perms = fs::metadata(path).ok().map(|m| m.permissions());
    fs::write(&tmp_path, new_bytes)
        .with_context(|| format!("Failed to write temp file {:?}", tmp_path))?;

    if let Some(perms) = orig_perms {
        let _ = fs::set_permissions(&tmp_path, perms);
    }

    if let Err(e) = fs::rename(&tmp_path, path) {
        let _ = fs::remove_file(&tmp_path);
        return Err(e.into());
    }
    Ok(())
}

pub fn apply_patch(path: &Path) -> Result<bool> {
    let file_name = path.file_name().unwrap_or_default().to_string_lossy().to_string();

    // Check pending patches first
    let pending_patch = path.with_extension("exe.pending_patch");
    if pending_patch.exists() {
        if fs::copy(&pending_patch, path).is_ok() {
            let _ = fs::remove_file(&pending_patch);
            println!("  {} {}: Applied pending patch successfully.", "[+]".green(), file_name);
        }
    }

    let status = inspect_binary(path)?;
    let has_license_sig = fs::read(path)
        .map(|b| count_occurrences(&b, SIG_LICENSE_REQ) + count_occurrences(&b, SIG_LICENSE_CAMEL))
        .unwrap_or(0) > 0;
    if status.ineligible == 0 && status.https_proxy == 0 && !has_license_sig {
        if status.inexigible > 0 {
            println!("  {} {}: Already patched (inexigible: {}, AG_LS_PROXY: {}).", "[i]".cyan(), file_name, status.inexigible, status.ag_proxy);
        } else {
            println!("  {} {}: No target signatures found.", "[?]".yellow(), file_name);
        }
        return Ok(false);
    }

    // Attempt zero-copy in-place memory mapped patch
    let file_res = OpenOptions::new().read(true).write(true).open(path);
    match file_res {
        Ok(file) => {
            let mut mmap = unsafe { MmapMut::map_mut(&file)? };

            let mut inel_replaced = 0;
            let mut lic_replaced = 0;
            let mut proxy_replaced = 0;

            for i in 0..mmap.len().saturating_sub(SIG_INELIGIBLE.len() - 1) {
                if &mmap[i..i + SIG_INELIGIBLE.len()] == SIG_INELIGIBLE {
                    mmap[i..i + SIG_INELIGIBLE.len()].copy_from_slice(SIG_INEXIGIBLE);
                    inel_replaced += 1;
                }
            }

            for i in 0..mmap.len().saturating_sub(SIG_LICENSE_REQ.len() - 1) {
                if &mmap[i..i + SIG_LICENSE_REQ.len()] == SIG_LICENSE_REQ {
                    mmap[i..i + SIG_LICENSE_REQ.len()].copy_from_slice(SIG_LICENXE_REQ);
                    lic_replaced += 1;
                }
            }

            for i in 0..mmap.len().saturating_sub(SIG_LICENSE_CAMEL.len() - 1) {
                if &mmap[i..i + SIG_LICENSE_CAMEL.len()] == SIG_LICENSE_CAMEL {
                    mmap[i..i + SIG_LICENSE_CAMEL.len()].copy_from_slice(SIG_LICENXE_CAMEL);
                    lic_replaced += 1;
                }
            }

            for i in 0..mmap.len().saturating_sub(SIG_HTTPS_PROXY.len() - 1) {
                if &mmap[i..i + SIG_HTTPS_PROXY.len()] == SIG_HTTPS_PROXY {
                    mmap[i..i + SIG_HTTPS_PROXY.len()].copy_from_slice(SIG_AG_PROXY);
                    proxy_replaced += 1;
                }
            }

            mmap.flush()?;
            drop(mmap);
            drop(file);
            resign_macos_if_needed(path);
            println!(
                "  {} {}: Patched successfully (region: {}, license 2.40: {}, proxy-channel: {}).",
                "[+]".green().bold(),
                file_name,
                inel_replaced,
                lic_replaced,
                proxy_replaced
            );
            Ok(true)
        }
        Err(e) => {
            // На Unix (Linux/Docker/macOS) обходим ETXTBSY (Text file busy) через атомарный tmp + rename!
            let mut bytes = fs::read(path)?;
            let inel_cnt = count_occurrences(&bytes, SIG_INELIGIBLE);
            let lic_cnt = count_occurrences(&bytes, SIG_LICENSE_REQ) + count_occurrences(&bytes, SIG_LICENSE_CAMEL);
            let proxy_cnt = count_occurrences(&bytes, SIG_HTTPS_PROXY);
            replace_slice_inplace(&mut bytes, SIG_INELIGIBLE, SIG_INEXIGIBLE);
            replace_slice_inplace(&mut bytes, SIG_LICENSE_REQ, SIG_LICENXE_REQ);
            replace_slice_inplace(&mut bytes, SIG_LICENSE_CAMEL, SIG_LICENXE_CAMEL);
            replace_slice_inplace(&mut bytes, SIG_HTTPS_PROXY, SIG_AG_PROXY);

            if cfg!(unix) {
                match atomic_replace_file(path, &bytes) {
                    Ok(()) => {
                        resign_macos_if_needed(path);
                        println!(
                            "  {} {}: Patched atomically without stopping container/process (region: {}, license 2.40: {}, proxy: {}).",
                            "[+]".green().bold(),
                            file_name,
                            inel_cnt,
                            lic_cnt,
                            proxy_cnt
                        );
                        return Ok(true);
                    }
                    Err(ae) => {
                        println!("  {} {}: Atomic patch failed ({}). Try running with sudo.", "[-]".red(), file_name, ae);
                        return Ok(false);
                    }
                }
            }

            // Windows fallback: pending_patch
            println!(
                "  {} {}: File is locked by active process ({}). Writing pending patch...",
                "[!]".yellow(),
                file_name,
                e
            );
            fs::write(&pending_patch, bytes)?;
            println!("      Pending patch written to: {:?}", pending_patch);
            Ok(false)
        }
    }
}

pub fn rollback_patch(path: &Path) -> Result<bool> {
    let file_name = path.file_name().unwrap_or_default().to_string_lossy().to_string();
    let file_res = OpenOptions::new().read(true).write(true).open(path);

    match file_res {
        Ok(file) => {
            let mut mmap = unsafe { MmapMut::map_mut(&file)? };
            let mut inel_restored = 0;
            let mut proxy_restored = 0;

            for i in 0..mmap.len().saturating_sub(SIG_INEXIGIBLE.len() - 1) {
                if &mmap[i..i + SIG_INEXIGIBLE.len()] == SIG_INEXIGIBLE {
                    mmap[i..i + SIG_INEXIGIBLE.len()].copy_from_slice(SIG_INELIGIBLE);
                    inel_restored += 1;
                }
            }

            for i in 0..mmap.len().saturating_sub(SIG_LICENXE_REQ.len() - 1) {
                if &mmap[i..i + SIG_LICENXE_REQ.len()] == SIG_LICENXE_REQ {
                    mmap[i..i + SIG_LICENXE_REQ.len()].copy_from_slice(SIG_LICENSE_REQ);
                }
            }

            for i in 0..mmap.len().saturating_sub(SIG_LICENXE_CAMEL.len() - 1) {
                if &mmap[i..i + SIG_LICENXE_CAMEL.len()] == SIG_LICENXE_CAMEL {
                    mmap[i..i + SIG_LICENXE_CAMEL.len()].copy_from_slice(SIG_LICENSE_CAMEL);
                }
            }

            for i in 0..mmap.len().saturating_sub(SIG_AG_PROXY.len() - 1) {
                if &mmap[i..i + SIG_AG_PROXY.len()] == SIG_AG_PROXY {
                    mmap[i..i + SIG_AG_PROXY.len()].copy_from_slice(SIG_HTTPS_PROXY);
                    proxy_restored += 1;
                }
            }

            mmap.flush()?;
            drop(mmap);
            drop(file);
            resign_macos_if_needed(path);
            println!(
                "  {} {}: Rollback complete (region: {}, proxy-channel: {}).",
                "[+]".green(),
                file_name,
                inel_restored,
                proxy_restored
            );
            Ok(true)
        }
        Err(e) => {
            if cfg!(unix) {
                if let Ok(mut bytes) = fs::read(path) {
                    replace_slice_inplace(&mut bytes, SIG_INEXIGIBLE, SIG_INELIGIBLE);
                    replace_slice_inplace(&mut bytes, SIG_LICENXE_REQ, SIG_LICENSE_REQ);
                    replace_slice_inplace(&mut bytes, SIG_LICENXE_CAMEL, SIG_LICENSE_CAMEL);
                    replace_slice_inplace(&mut bytes, SIG_AG_PROXY, SIG_HTTPS_PROXY);
                    if atomic_replace_file(path, &bytes).is_ok() {
                        resign_macos_if_needed(path);
                        println!("  {} {}: Atomically rolled back.", "[+]".green(), file_name);
                        return Ok(true);
                    }
                }
            }
            println!("  {} {}: Cannot rollback, file is locked: {}", "[-]".red(), file_name, e);
            Ok(false)
        }
    }
}

fn count_occurrences(haystack: &[u8], needle: &[u8]) -> usize {
    if needle.is_empty() || haystack.len() < needle.len() {
        return 0;
    }
    haystack.windows(needle.len()).filter(|w| *w == needle).count()
}

fn replace_slice_inplace(data: &mut [u8], needle: &[u8], replacement: &[u8]) {
    assert_eq!(needle.len(), replacement.len());
    let nlen = needle.len();
    for i in 0..data.len().saturating_sub(nlen - 1) {
        if &data[i..i + nlen] == needle {
            data[i..i + nlen].copy_from_slice(replacement);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_valid_binary_filter() {
        assert!(is_valid_binary_name(Path::new("/usr/bin/agy")));
        assert!(is_valid_binary_name(Path::new("/opt/antigravity/resources/bin/language_server")));
        assert!(is_valid_binary_name(Path::new("/opt/antigravity/bin/language_server_linux_x64")));
        assert!(!is_valid_binary_name(Path::new("/opt/antigravity/resources/bin/agy-desktop-rtc")));
        assert!(!is_valid_binary_name(Path::new("/opt/antigravity/resources/bin/agy-helper")));
    }

    #[test]
    fn test_length_preserving_patch_and_rollback() {
        let mut buf = b"prefix ineligible_tiers middle ineligible_reason https_proxy suffix".to_vec();
        let orig = buf.clone();
        replace_slice_inplace(&mut buf, SIG_INELIGIBLE, SIG_INEXIGIBLE);
        replace_slice_inplace(&mut buf, SIG_HTTPS_PROXY, SIG_AG_PROXY);
        assert_eq!(buf.len(), orig.len());
        assert_eq!(count_occurrences(&buf, SIG_INELIGIBLE), 0);
        assert_eq!(count_occurrences(&buf, SIG_INEXIGIBLE), 2);
        assert_eq!(count_occurrences(&buf, SIG_AG_PROXY), 1);

        replace_slice_inplace(&mut buf, SIG_INEXIGIBLE, SIG_INELIGIBLE);
        replace_slice_inplace(&mut buf, SIG_AG_PROXY, SIG_HTTPS_PROXY);
        assert_eq!(buf, orig);
    }

    #[test]
    fn test_parse_homebrew_exec_wrapper() {
        let script = "#!/bin/sh\n# Homebrew cask wrapper\nexec '/Applications/Antigravity.app/Contents/Resources/bin/agy' \"$@\"\n";
        assert_eq!(
            parse_posix_exec_wrapper(script),
            Some(PathBuf::from("/Applications/Antigravity.app/Contents/Resources/bin/agy"))
        );

        let script_env = "#!/usr/bin/env bash\nexec FOO=1 \"/opt/homebrew/Caskroom/antigravity/2.42/Antigravity.app/Contents/Resources/bin/agy\" \"$@\"\n";
        assert_eq!(
            parse_posix_exec_wrapper(script_env),
            Some(PathBuf::from("/opt/homebrew/Caskroom/antigravity/2.42/Antigravity.app/Contents/Resources/bin/agy"))
        );

        assert_eq!(parse_posix_exec_wrapper("not a script"), None);
    }
}
