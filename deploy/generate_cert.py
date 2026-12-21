# deploy/generate_cert.py
# Catatan CS50 AI Policy: Generator otomatis Root CA & Sertifikat Server TLS (X.509 v3 dengan SAN)
# menggunakan library cryptography agar berjalan offline di sistem konvensional maupun Docker.

import ipaddress
import os
import socket
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CERT_DIR = os.path.join(os.path.dirname(__file__), "certs")
ENV_PATH = os.path.join(BASE_DIR, ".env")

if os.path.exists(ENV_PATH):
    load_dotenv(ENV_PATH)


def _detect_local_ip():
    """Mendeteksi IP LAN utama komputer saat dijalankan secara konvensional."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return None


def _ensure_root_ca(ca_key_path, ca_crt_path):
    """Memuat atau membuat Root CA lokal sekolah (berlaku 10 tahun)."""
    if os.path.exists(ca_key_path) and os.path.exists(ca_crt_path):
        with open(ca_key_path, "rb") as f:
            ca_key = serialization.load_pem_private_key(f.read(), password=None)
        with open(ca_crt_path, "rb") as f:
            ca_cert = x509.load_pem_x509_certificate(f.read())
        return ca_key, ca_cert

    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "ID"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "NetLab TKJ Local CA"),
        x509.NameAttribute(NameOID.COMMON_NAME, "NetLab TKJ Root CA"),
    ])

    now = datetime.now(timezone.utc)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True,
                crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    with open(ca_key_path, "wb") as f:
        f.write(ca_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ))
    with open(ca_crt_path, "wb") as f:
        f.write(ca_cert.public_bytes(serialization.Encoding.PEM))

    print(f"[CertGen] Root CA baru dibuat di: {ca_crt_path}")
    return ca_key, ca_cert


def generate_server_cert(force=False):
    os.makedirs(CERT_DIR, exist_ok=True)
    ca_key_path = os.path.join(CERT_DIR, "rootCA.key")
    ca_crt_path = os.path.join(CERT_DIR, "rootCA.crt")
    srv_key_path = os.path.join(CERT_DIR, "server.key")
    srv_crt_path = os.path.join(CERT_DIR, "server.crt")

    if not force and os.path.exists(srv_key_path) and os.path.exists(srv_crt_path):
        print("[CertGen] Sertifikat server sudah tersedia. Lewati pembuatan ulang.")
        return

    ca_key, ca_cert = _ensure_root_ca(ca_key_path, ca_crt_path)
    srv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    # Kumpulkan daftar IP & Domain untuk Subject Alternative Name (SAN)
    san_entries = []
    domains = {"localhost", "netlab-tkj.local"}
    extra_domains = os.environ.get("CERT_SAN_DOMAINS", "").strip()
    for d in extra_domains.split(","):
        if d.strip():
            domains.add(d.strip())
    for d in sorted(domains):
        san_entries.append(x509.DNSName(d))

    ips = {"127.0.0.1"}
    detected_ip = _detect_local_ip()
    if detected_ip:
        ips.add(detected_ip)
    extra_ips = os.environ.get("CERT_SAN_IPS", "").strip()
    for ip_str in extra_ips.split(","):
        if ip_str.strip():
            ips.add(ip_str.strip())

    for ip_str in sorted(ips):
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            pass

    subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "ID"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "NetLab TKJ Server"),
        x509.NameAttribute(NameOID.COMMON_NAME, "netlab-tkj.local"),
    ])

    now = datetime.now(timezone.utc)
    srv_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(srv_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=397))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=True,
                data_encipherment=False, key_agreement=False, key_cert_sign=False,
                crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    with open(srv_key_path, "wb") as f:
        f.write(srv_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ))
    with open(srv_crt_path, "wb") as f:
        f.write(srv_cert.public_bytes(serialization.Encoding.PEM))

    print(f"[CertGen] Sertifikat HTTPS server dibuat untuk IP={sorted(ips)}, DNS={sorted(domains)}")


if __name__ == "__main__":
    generate_server_cert()