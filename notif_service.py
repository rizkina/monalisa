# notif_service.py
# Catatan CS50 AI Policy: Layanan notifikasi non-blocking Telegram Bot & Webhook/WA Gateway
# serta rekap pengingat peminjaman lintas DBMS (penanganan naive/aware datetime) dibuat bersama AI.

from datetime import datetime, timedelta, timezone
import requests
from sqlalchemy.orm import joinedload

from models import db, NotifConfig, Peminjaman, Perbaikan, Bahan, utc_now


def _to_utc_aware(dt):
    """Menyamakan datetime naive (SQLite) dan aware (PostgreSQL) sebelum dihitung selisihnya."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _fmt_wib(dt):
    aware = _to_utc_aware(dt)
    if not aware:
        return "-"
    wib = aware + timedelta(hours=7)
    return wib.strftime("%d/%m/%Y %H:%M WIB")


def get_or_create_notif_config():
    cfg = NotifConfig.query.first()
    if not cfg:
        cfg = NotifConfig()
        db.session.add(cfg)
        db.session.commit()
    return cfg


def send_notification_message(message, event_type="info", cfg_override=None):
    """
    Mengirim pesan ke Telegram dan/atau Webhook secara aman (timeout 4 detik).
    Mengembalikan tuple (success_bool, summary_status).
    """
    cfg = cfg_override or get_or_create_notif_config()
    sent_channels = []
    errors = []

    # 1. Kirim via Telegram Bot API
    if cfg.telegram_enabled and cfg.telegram_bot_token and cfg.telegram_chat_id:
        try:
            url = f"https://api.telegram.org/bot{cfg.telegram_bot_token.strip()}/sendMessage"
            resp = requests.post(
                url,
                json={
                    "chat_id": cfg.telegram_chat_id.strip(),
                    "text": message,
                },
                timeout=4,
            )
            if resp.ok:
                sent_channels.append("Telegram")
            else:
                errors.append(f"Telegram HTTP {resp.status_code}")
        except Exception as err:
            errors.append(f"Telegram: {str(err)[:80]}")

    # 2. Kirim via Webhook / WhatsApp Gateway (Fonnte / WAHA / n8n)
    if cfg.webhook_enabled and cfg.webhook_url:
        try:
            headers = {"Content-Type": "application/json"}
            if cfg.webhook_token:
                headers["Authorization"] = cfg.webhook_token.strip()
            payload = {
                "event": event_type,
                "target": (cfg.webhook_target or "").strip(),
                "message": message,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            resp = requests.post(cfg.webhook_url.strip(), json=payload, headers=headers, timeout=4)
            if resp.ok:
                sent_channels.append("Webhook/WA")
            else:
                errors.append(f"Webhook HTTP {resp.status_code}")
        except Exception as err:
            errors.append(f"Webhook: {str(err)[:80]}")

    if not sent_channels and not errors:
        return False, "Tidak ada kanal notifikasi yang aktif."

    if cfg_override is None:
        cfg.last_sent_at = utc_now()
        if errors:
            cfg.last_sent_status = f"Sebagian gagal ({', '.join(errors)})"
        else:
            cfg.last_sent_status = f"Terkirim via {', '.join(sent_channels)}"
        db.session.commit()

    if sent_channels and not errors:
        return True, f"Terkirim via {', '.join(sent_channels)}."
    if sent_channels and errors:
        return True, f"Terkirim ke {', '.join(sent_channels)}, namun gagal di: {', '.join(errors)}."
    return False, f"Gagal mengirim notifikasi: {', '.join(errors)}."


def notify_event_damage(kode_aset, nama_barang, pelapor, keluhan):
    cfg = get_or_create_notif_config()
    if not cfg.notify_on_damage:
        return
    msg = (
        f"[PERBAIKAN LAB TKJ]\n"
        f"Perangkat: {kode_aset} - {nama_barang}\n"
        f"Pelapor: {pelapor}\n"
        f"Keluhan: {keluhan}\n"
        f"Waktu: {_fmt_wib(utc_now())}"
    )
    send_notification_message(msg, event_type="damage_report")


def notify_event_borrow(kode_aset, nama_barang, peminjam, keperluan):
    cfg = get_or_create_notif_config()
    if not cfg.notify_on_borrow:
        return
    msg = (
        f"[PEMINJAMAN ALAT LAB]\n"
        f"Alat: {kode_aset} - {nama_barang}\n"
        f"Peminjam: {peminjam}\n"
        f"Keperluan: {keperluan}\n"
        f"Waktu: {_fmt_wib(utc_now())}"
    )
    send_notification_message(msg, event_type="borrow")


def notify_event_low_stock(bahan):
    cfg = get_or_create_notif_config()
    if not cfg.notify_on_low_stock:
        return
    if bahan.stok_tersedia > bahan.stok_minimum:
        return
    msg = (
        f"[PERINGATAN STOK MENIPIS]\n"
        f"Bahan: {bahan.kode_bahan} - {bahan.nama_bahan}\n"
        f"Sisa Stok: {bahan.stok_tersedia:g} {bahan.satuan} (Batas Min: {bahan.stok_minimum:g})\n"
        f"Lokasi: {bahan.lokasi_simpan or '-'}"
    )
    send_notification_message(msg, event_type="low_stock")


def build_daily_reminder_message(get_nama_peminjam_fn):
    """Menyusun teks rekap pengingat pinjaman belum kembali, antrean perbaikan, & stok menipis."""
    cfg = get_or_create_notif_config()
    now_utc = utc_now()
    batas_jam = max(1, int(cfg.overdue_hours or 8))

    aktif_pinjam = (
        Peminjaman.query.options(
            joinedload(Peminjaman.barang),
            joinedload(Peminjaman.siswa),
            joinedload(Peminjaman.guru),
            joinedload(Peminjaman.tamu),
        )
        .filter_by(status_pinjam="Aktif")
        .order_by(Peminjaman.tanggal_pinjam.asc())
        .all()
    )

    overdue_lines = []
    for p in aktif_pinjam:
        pinjam_dt = _to_utc_aware(p.tanggal_pinjam)
        jam_berlalu = (now_utc - pinjam_dt).total_seconds() / 3600.0
        if jam_berlalu >= batas_jam:
            overdue_lines.append(
                f"- {p.barang.kode_aset} ({p.barang.nama_barang}) | {get_nama_peminjam_fn(p)} | {int(jam_berlalu)} jam"
            )

    antri_perbaikan = Perbaikan.query.filter(Perbaikan.status_perbaikan != "Selesai").count()
    stok_menipis = Bahan.query.filter(Bahan.stok_tersedia <= Bahan.stok_minimum).all()

    lines = [
        f"[REKAP HARIAN LAB TKJ - {_fmt_wib(now_utc)}]",
        f"Total Alat Sedang Dipinjam: {len(aktif_pinjam)} unit",
        f"Pinjaman Melewati {batas_jam} Jam: {len(overdue_lines)} unit",
    ]
    if overdue_lines:
        lines.extend(overdue_lines[:15])
        if len(overdue_lines) > 15:
            lines.append(f"... dan {len(overdue_lines) - 15} lainnya.")

    lines.append(f"\nTiket Perbaikan Aktif: {antri_perbaikan} tiket")
    if stok_menipis:
        lines.append(f"Bahan Stok Menipis ({len(stok_menipis)} item):")
        for bh in stok_menipis[:10]:
            lines.append(f"- {bh.nama_bahan}: sisa {bh.stok_tersedia:g} {bh.satuan}")

    return "\n".join(lines), len(overdue_lines), len(stok_menipis)