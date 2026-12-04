// Copyright 2026 ZeminRisk Contributors (Apache-2.0)
//! Pure-Rust offline 30m GeoTIFF DEM reader & Mapbox Terrarium RGB-PNG tile renderer
//! backing the `zemin-dem://localhost/{region}/{z}/{x}/{y}.png` custom Tauri protocol.

use flate2::read::ZlibDecoder;
use flate2::write::ZlibEncoder;
use flate2::Compression;
use std::collections::HashMap;
use std::io::{Read, Write};
use std::path::Path;
use std::sync::{Arc, OnceLock, RwLock};

const TILE_SIZE: usize = 256;

struct CachedDemRaster {
    width: usize,
    height: usize,
    origin_lon: f64,
    origin_lat: f64,
    scale_lon: f64,
    scale_lat: f64,
    elev: Vec<f32>,
}

impl CachedDemRaster {
    #[inline]
    fn sample_bilinear(&self, lon: f64, lat: f64) -> f32 {
        let col = (lon - self.origin_lon) / self.scale_lon - 0.5;
        let row = (self.origin_lat - lat) / self.scale_lat - 0.5;
        if col < -0.5 || row < -0.5 || col > (self.width as f64) || row > (self.height as f64) {
            return 0.0;
        }
        let cx = col.clamp(0.0, (self.width - 1) as f64);
        let ry = row.clamp(0.0, (self.height - 1) as f64);
        let c0 = cx.floor() as usize;
        let r0 = ry.floor() as usize;
        let c1 = (c0 + 1).min(self.width - 1);
        let r1 = (r0 + 1).min(self.height - 1);
        let dc = (cx - c0 as f64) as f32;
        let dr = (ry - r0 as f64) as f32;

        let v00 = self.elev[r0 * self.width + c0];
        let v01 = self.elev[r0 * self.width + c1];
        let v10 = self.elev[r1 * self.width + c0];
        let v11 = self.elev[r1 * self.width + c1];
        let v00 = if v00.is_finite() { v00 } else { 0.0 };
        let v01 = if v01.is_finite() { v01 } else { 0.0 };
        let v10 = if v10.is_finite() { v10 } else { 0.0 };
        let v11 = if v11.is_finite() { v11 } else { 0.0 };
        let top = v00 * (1.0 - dc) + v01 * dc;
        let bot = v10 * (1.0 - dc) + v11 * dc;
        top * (1.0 - dr) + bot * dr
    }
}

static DEM_CACHE: OnceLock<RwLock<HashMap<String, Arc<CachedDemRaster>>>> = OnceLock::new();

fn dem_cache() -> &'static RwLock<HashMap<String, Arc<CachedDemRaster>>> {
    DEM_CACHE.get_or_init(|| RwLock::new(HashMap::new()))
}

#[inline]
fn rd_u16(buf: &[u8], off: usize, le: bool) -> Option<u16> {
    let b: [u8; 2] = buf.get(off..off + 2)?.try_into().ok()?;
    Some(if le {
        u16::from_le_bytes(b)
    } else {
        u16::from_be_bytes(b)
    })
}

#[inline]
fn rd_u32(buf: &[u8], off: usize, le: bool) -> Option<u32> {
    let b: [u8; 4] = buf.get(off..off + 4)?.try_into().ok()?;
    Some(if le {
        u32::from_le_bytes(b)
    } else {
        u32::from_be_bytes(b)
    })
}

#[inline]
fn rd_f64(buf: &[u8], off: usize, le: bool) -> Option<f64> {
    let b: [u8; 8] = buf.get(off..off + 8)?.try_into().ok()?;
    Some(if le {
        f64::from_le_bytes(b)
    } else {
        f64::from_be_bytes(b)
    })
}

#[inline]
fn rd_f32(buf: &[u8], off: usize, le: bool) -> Option<f32> {
    let b: [u8; 4] = buf.get(off..off + 4)?.try_into().ok()?;
    Some(if le {
        f32::from_le_bytes(b)
    } else {
        f32::from_be_bytes(b)
    })
}

fn read_tag_u64_vec(
    buf: &[u8],
    field_type: u16,
    count: usize,
    val_off: usize,
    le: bool,
) -> Option<Vec<u64>> {
    let elem_size = match field_type {
        1 => 1, // BYTE
        3 => 2, // SHORT
        4 => 4, // LONG
        _ => return None,
    };
    let total = elem_size * count;
    let start = if total <= 4 {
        val_off
    } else {
        rd_u32(buf, val_off, le)? as usize
    };
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let p = start + i * elem_size;
        let v = match field_type {
            1 => *buf.get(p)? as u64,
            3 => rd_u16(buf, p, le)? as u64,
            4 => rd_u32(buf, p, le)? as u64,
            _ => return None,
        };
        out.push(v);
    }
    Some(out)
}

fn read_tag_f64_vec(
    buf: &[u8],
    field_type: u16,
    count: usize,
    val_off: usize,
    le: bool,
) -> Option<Vec<f64>> {
    if field_type != 12 {
        return None;
    }
    let start = rd_u32(buf, val_off, le)? as usize;
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        out.push(rd_f64(buf, start + i * 8, le)?);
    }
    Some(out)
}

fn decode_float32_block(
    raw: &[u8],
    compression: u16,
    predictor: u16,
    row_px: usize,
    le: bool,
) -> Result<Vec<f32>, String> {
    let mut bytes = match compression {
        1 => raw.to_vec(),
        8 | 32946 => {
            let mut dec = ZlibDecoder::new(raw);
            let mut out = Vec::new();
            dec.read_to_end(&mut out)
                .map_err(|e| format!("GeoTIFF deflate error: {e}"))?;
            out
        }
        other => return Err(format!("Unsupported GeoTIFF compression {other}")),
    };

    if predictor == 3 && row_px > 0 {
        // TIFF floating-point horizontal differencing predictor (Adobe TechNote 3)
        let row_bytes = row_px * 4;
        let nrows = bytes.len() / row_bytes;
        let mut unpacked = vec![0_u8; bytes.len()];
        for r in 0..nrows {
            let src = &mut bytes[r * row_bytes..(r + 1) * row_bytes];
            for i in 1..row_bytes {
                src[i] = src[i].wrapping_add(src[i - 1]);
            }
            let dst = &mut unpacked[r * row_bytes..(r + 1) * row_bytes];
            for c in 0..row_px {
                // Standard big-endian byte planes in TIFF predictor 3
                let b0 = src[c];
                let b1 = src[row_px + c];
                let b2 = src[2 * row_px + c];
                let b3 = src[3 * row_px + c];
                if le {
                    dst[c * 4] = b3;
                    dst[c * 4 + 1] = b2;
                    dst[c * 4 + 2] = b1;
                    dst[c * 4 + 3] = b0;
                } else {
                    dst[c * 4] = b0;
                    dst[c * 4 + 1] = b1;
                    dst[c * 4 + 2] = b2;
                    dst[c * 4 + 3] = b3;
                }
            }
        }
        bytes = unpacked;
    }

    let n = bytes.len() / 4;
    let mut vals = Vec::with_capacity(n);
    for i in 0..n {
        vals.push(rd_f32(&bytes, i * 4, le).unwrap_or(0.0));
    }
    Ok(vals)
}

fn load_geotiff_dem(path: &Path) -> Result<CachedDemRaster, String> {
    let data = std::fs::read(path).map_err(|e| format!("read DEM {}: {e}", path.display()))?;
    if data.len() < 16 {
        return Err("GeoTIFF file too short".to_string());
    }
    let le = match &data[0..2] {
        b"II" => true,
        b"MM" => false,
        _ => return Err("Invalid TIFF byte order marker".to_string()),
    };
    let magic = rd_u16(&data, 2, le).ok_or("Missing TIFF magic")?;
    if magic != 42 {
        return Err(format!("Unsupported TIFF magic {magic} (expected 42)"));
    }
    let ifd_off = rd_u32(&data, 4, le).ok_or("Missing IFD offset")? as usize;
    let num_entries = rd_u16(&data, ifd_off, le).ok_or("Missing IFD count")? as usize;

    let mut width = 0_usize;
    let mut height = 0_usize;
    let mut compression = 1_u16;
    let mut predictor = 1_u16;
    let mut bits_per_sample = 32_u16;
    let mut sample_format = 3_u16;
    let mut tile_w = 0_usize;
    let mut tile_h = 0_usize;
    let mut tile_offsets: Vec<u64> = Vec::new();
    let mut tile_counts: Vec<u64> = Vec::new();
    let mut strip_offsets: Vec<u64> = Vec::new();
    let mut strip_counts: Vec<u64> = Vec::new();
    let mut rows_per_strip = 0_usize;
    let mut pixel_scale: Vec<f64> = Vec::new();
    let mut tiepoints: Vec<f64> = Vec::new();

    for idx in 0..num_entries {
        let eoff = ifd_off + 2 + idx * 12;
        if eoff + 12 > data.len() {
            break;
        }
        let tag = rd_u16(&data, eoff, le).unwrap_or(0);
        let ftype = rd_u16(&data, eoff + 2, le).unwrap_or(0);
        let count = rd_u32(&data, eoff + 4, le).unwrap_or(0) as usize;
        let voff = eoff + 8;

        match tag {
            256 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    width = v[0] as usize;
                }
            }
            257 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    height = v[0] as usize;
                }
            }
            258 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    bits_per_sample = v[0] as u16;
                }
            }
            259 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    compression = v[0] as u16;
                }
            }
            273 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    strip_offsets = v;
                }
            }
            278 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    rows_per_strip = v[0] as usize;
                }
            }
            279 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    strip_counts = v;
                }
            }
            317 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    predictor = v[0] as u16;
                }
            }
            322 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    tile_w = v[0] as usize;
                }
            }
            323 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    tile_h = v[0] as usize;
                }
            }
            324 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    tile_offsets = v;
                }
            }
            325 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    tile_counts = v;
                }
            }
            339 => {
                if let Some(v) = read_tag_u64_vec(&data, ftype, count, voff, le) {
                    sample_format = v[0] as u16;
                }
            }
            33550 => {
                if let Some(v) = read_tag_f64_vec(&data, ftype, count, voff, le) {
                    pixel_scale = v;
                }
            }
            33922 => {
                if let Some(v) = read_tag_f64_vec(&data, ftype, count, voff, le) {
                    tiepoints = v;
                }
            }
            _ => {}
        }
    }

    if width == 0 || height == 0 || bits_per_sample != 32 || sample_format != 3 {
        return Err(format!(
            "Unsupported DEM GeoTIFF layout ({width}x{height}, bps={bits_per_sample}, fmt={sample_format})"
        ));
    }
    if pixel_scale.len() < 2 || tiepoints.len() < 6 {
        return Err("Missing GeoTIFF ModelPixelScale / ModelTiepoint tags".to_string());
    }

    let scale_lon = pixel_scale[0].abs();
    let scale_lat = pixel_scale[1].abs();
    let origin_lon = tiepoints[3] - tiepoints[0] * scale_lon;
    let origin_lat = tiepoints[4] + tiepoints[1] * scale_lat;

    let mut elev = vec![0.0_f32; width * height];
    if !tile_offsets.is_empty() && tile_w > 0 && tile_h > 0 {
        let tiles_x = width.div_ceil(tile_w);
        let tiles_y = height.div_ceil(tile_h);
        for ty in 0..tiles_y {
            for tx in 0..tiles_x {
                let tid = ty * tiles_x + tx;
                if tid >= tile_offsets.len() || tid >= tile_counts.len() {
                    continue;
                }
                let off = tile_offsets[tid] as usize;
                let cnt = tile_counts[tid] as usize;
                let Some(slice) = data.get(off..off + cnt) else {
                    continue;
                };
                let block = decode_float32_block(slice, compression, predictor, tile_w, le)?;
                for r in 0..tile_h {
                    let gy = ty * tile_h + r;
                    if gy >= height {
                        break;
                    }
                    for c in 0..tile_w {
                        let gx = tx * tile_w + c;
                        if gx >= width {
                            break;
                        }
                        if let Some(&val) = block.get(r * tile_w + c) {
                            elev[gy * width + gx] = val;
                        }
                    }
                }
            }
        }
    } else if !strip_offsets.is_empty() {
        let rps = if rows_per_strip > 0 {
            rows_per_strip
        } else {
            height
        };
        for (s_idx, (&off_u64, &cnt_u64)) in
            strip_offsets.iter().zip(strip_counts.iter()).enumerate()
        {
            let off = off_u64 as usize;
            let cnt = cnt_u64 as usize;
            let Some(slice) = data.get(off..off + cnt) else {
                continue;
            };
            let block = decode_float32_block(slice, compression, predictor, width, le)?;
            let row0 = s_idx * rps;
            for r in 0..rps {
                let gy = row0 + r;
                if gy >= height {
                    break;
                }
                for c in 0..width {
                    if let Some(&val) = block.get(r * width + c) {
                        elev[gy * width + c] = val;
                    }
                }
            }
        }
    } else {
        return Err("GeoTIFF contains neither TileOffsets nor StripOffsets".to_string());
    }

    Ok(CachedDemRaster {
        width,
        height,
        origin_lon,
        origin_lat,
        scale_lon,
        scale_lat,
        elev,
    })
}

fn ensure_dem_loaded(region: &str, data_prod_dir: &Path) -> Result<Arc<CachedDemRaster>, String> {
    let key = region.trim().to_ascii_lowercase();
    {
        let guard = dem_cache()
            .read()
            .map_err(|_| "DEM cache lock poisoned".to_string())?;
        if let Some(existing) = guard.get(&key) {
            return Ok(Arc::clone(existing));
        }
    }
    let path = data_prod_dir.join(format!("{key}_dem_30m.tif"));
    if !path.exists() {
        return Err(format!("Local DEM GeoTIFF not found: {}", path.display()));
    }
    let loaded = Arc::new(load_geotiff_dem(&path)?);
    let mut guard = dem_cache()
        .write()
        .map_err(|_| "DEM cache write lock poisoned".to_string())?;
    guard.insert(key, Arc::clone(&loaded));
    Ok(loaded)
}

fn write_png_chunk(out: &mut Vec<u8>, chunk_type: &[u8; 4], data: &[u8]) {
    out.extend_from_slice(&(data.len() as u32).to_be_bytes());
    out.extend_from_slice(chunk_type);
    out.extend_from_slice(data);
    let mut hasher = crc32fast::Hasher::new();
    hasher.update(chunk_type);
    hasher.update(data);
    out.extend_from_slice(&hasher.finalize().to_be_bytes());
}

fn encode_rgb_png(width: usize, height: usize, rgb: &[u8]) -> Result<Vec<u8>, String> {
    let mut raw = Vec::with_capacity(height * (1 + width * 3));
    for r in 0..height {
        raw.push(0_u8); // PNG filter None
        let start = r * width * 3;
        raw.extend_from_slice(&rgb[start..start + width * 3]);
    }
    let mut enc = ZlibEncoder::new(Vec::new(), Compression::fast());
    enc.write_all(&raw)
        .map_err(|e| format!("PNG zlib write error: {e}"))?;
    let compressed = enc
        .finish()
        .map_err(|e| format!("PNG zlib finish error: {e}"))?;

    let mut png = Vec::with_capacity(compressed.len() + 64);
    png.extend_from_slice(b"\x89PNG\r\n\x1a\n");
    let mut ihdr = Vec::with_capacity(13);
    ihdr.extend_from_slice(&(width as u32).to_be_bytes());
    ihdr.extend_from_slice(&(height as u32).to_be_bytes());
    ihdr.extend_from_slice(&[8, 2, 0, 0, 0]);
    write_png_chunk(&mut png, b"IHDR", &ihdr);
    write_png_chunk(&mut png, b"IDAT", &compressed);
    write_png_chunk(&mut png, b"IEND", &[]);
    Ok(png)
}

/// Parse `/{region}/{z}/{x}/{y}.png` from a `zemin-dem://` custom URI path.
pub fn parse_dem_uri(uri_path: &str) -> Option<(String, u8, u32, u32)> {
    let trimmed = uri_path.trim_start_matches('/');
    let parts: Vec<&str> = trimmed.split('/').collect();
    if parts.len() != 4 {
        return None;
    }
    let region = parts[0].trim().to_ascii_lowercase();
    let z: u8 = parts[1].parse().ok()?;
    let x: u32 = parts[2].parse().ok()?;
    let y_str = parts[3].strip_suffix(".png").unwrap_or(parts[3]);
    let y: u32 = y_str.parse().ok()?;
    if region.is_empty() || z > 16 {
        return None;
    }
    let max_coord = (1_u32 << z) - 1;
    if x > max_coord || y > max_coord {
        return None;
    }
    Some((region, z, x, y))
}

/// Render a `256x256` Mapbox Terrarium RGB PNG tile directly from local `{region}_dem_30m.tif`.
pub fn render_offline_dem_tile(
    region: &str,
    z: u8,
    x: u32,
    y: u32,
    data_prod_dir: &Path,
) -> Result<Vec<u8>, String> {
    let dem = ensure_dem_loaded(region, data_prod_dir)?;
    let n = (1_u64 << z) as f64;
    let mut rgb = vec![0_u8; TILE_SIZE * TILE_SIZE * 3];

    for py in 0..TILE_SIZE {
        let ny = (y as f64 + (py as f64 + 0.5) / TILE_SIZE as f64) / n;
        let lat_rad = (std::f64::consts::PI * (1.0 - 2.0 * ny)).sinh().atan();
        let lat = lat_rad.to_degrees();
        for px in 0..TILE_SIZE {
            let nx = (x as f64 + (px as f64 + 0.5) / TILE_SIZE as f64) / n;
            let lon = nx * 360.0 - 180.0;
            let elev = dem.sample_bilinear(lon, lat) as f64;
            let shifted = (elev + 32768.0).clamp(0.0, 65535.996);
            let r = (shifted / 256.0).floor() as u8;
            let g = (shifted % 256.0).floor() as u8;
            let b = ((shifted - shifted.floor()) * 256.0).floor() as u8;
            let idx = (py * TILE_SIZE + px) * 3;
            rgb[idx] = r;
            rgb[idx + 1] = g;
            rgb[idx + 2] = b;
        }
    }
    encode_rgb_png(TILE_SIZE, TILE_SIZE, &rgb)
}

pub fn handle_dem_request(uri_path: &str, data_prod_dir: &Path) -> (u16, &'static str, Vec<u8>) {
    let Some((region, z, x, y)) = parse_dem_uri(uri_path) else {
        return (400, "text/plain", b"Invalid DEM tile path".to_vec());
    };
    match render_offline_dem_tile(&region, z, x, y, data_prod_dir) {
        Ok(png) => (200, "image/png", png),
        Err(err) => (404, "text/plain", err.into_bytes()),
    }
}
