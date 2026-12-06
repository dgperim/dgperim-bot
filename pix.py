"""
pix.py — Geração de Pix copia-e-cola (BR Code / EMV) + QR Code.

Gera um payload BR Code válido com:
  * chave Pix (campo 26-01)
  * nome do recebedor (59, até 25 caracteres)
  * cidade (60, até 15 caracteres)
  * valor (54, em reais, com 2 casas decimais)
  * txid único por venda (62-05, até 25 caracteres alfanuméricos)
  * CRC16-CCITT (63) calculado corretamente

IMPORTANTE: este é um Pix copia-e-cola com txid. O recebedor identifica
o pagamento pelo valor exato + txid no extrato. A chave Pix sozinha NÃO
avisa o bot quando o pagamento cai — a confirmação é manual, pelo
comando /confirmar-pagamento. Confirmação automática exigiria um
gateway de pagamento (ex.: Mercado Pago) com webhook.
"""

from __future__ import annotations

import random
import re
import string
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import qrcode
from qrcode.constants import ERROR_CORRECT_M


# ---------------------------------------------------------------------------
# CRC16-CCITT (polinômio 0x1021, valor inicial 0xFFFF) — exigido pelo BR Code
# ---------------------------------------------------------------------------
def crc16(payload: str) -> str:
    """Calcula o CRC16 do payload (sem o campo 63) e devolve 4 hex maiúsculos."""
    crc = 0xFFFF
    for byte in payload.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


# ---------------------------------------------------------------------------
# Helpers EMV (TLV: id 2 dígitos + tamanho 2 dígitos + valor)
# ---------------------------------------------------------------------------
def _tlv(codigo: str, valor: str) -> str:
    return f"{codigo}{len(valor.encode('utf-8')):02d}{valor}"


def _limpar_texto(texto: str, max_len: int) -> str:
    """Remove acentos comuns, mantém ASCII e corta no limite do BR Code."""
    import unicodedata

    normalizado = unicodedata.normalize("NFKD", texto)
    ascii_txt = "".join(c for c in normalizado if not unicodedata.combining(c))
    ascii_txt = re.sub(r"[^A-Za-z0-9 .\-&]", "", ascii_txt).strip()
    return ascii_txt[:max_len] or "DGPerim"


def gerar_txid(prefixo: str = "DGPERIM") -> str:
    """Gera um txid único, alfanumérico, com no máximo 25 caracteres.

    Formato: DGPERIM + AAAAMMDDHHMMSS (14) + 3 aleatórios = 24 caracteres.
    O txid é o que permite identificar a venda no extrato.
    """
    agora = datetime.now().strftime("%Y%m%d%H%M%S")
    sufixo = "".join(random.choices(string.ascii_uppercase + string.digits, k=3))
    txid = f"{prefixo}{agora}{sufixo}"
    return txid[:25]


def normalizar_valor(valor) -> Decimal:
    """Aceita str/float/int/Decimal e devolve Decimal com 2 casas."""
    try:
        dec = Decimal(str(valor)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Valor inválido: {valor!r}") from exc
    if dec <= 0:
        raise ValueError("O valor do Pix precisa ser maior que zero.")
    return dec


def gerar_payload(
    chave_pix: str,
    nome: str,
    cidade: str,
    valor,
    txid: str | None = None,
    descricao: str | None = None,
) -> tuple[str, str]:
    """Monta o payload BR Code e devolve (payload_completo, txid_usado).

    Campos:
      00 Payload Format Indicator = "01"
      26 Merchant Account Information
         00 GUI = "br.gov.bcb.pix"
         01 chave Pix
         02 descrição (opcional)
      52 Merchant Category Code = "0000"
      53 Moeda = "986" (BRL)
      54 Valor = "54.00"
      58 País = "BR"
      59 Nome do recebedor (até 25)
      60 Cidade (até 15)
      62 Additional Data
         05 txid
      63 CRC16
    """
    chave = (chave_pix or "").strip()
    if not chave:
        raise ValueError("PIX_KEY não configurada. Defina a chave Pix no .env.")
    if len(chave) > 77:
        raise ValueError("A chave Pix é longa demais (máx. 77 caracteres).")

    txid_usado = txid or gerar_txid()
    txid_usado = re.sub(r"[^A-Za-z0-9]", "", txid_usado)[:25]
    if not txid_usado:
        raise ValueError("txid inválido.")

    valor_dec = normalizar_valor(valor)
    valor_str = f"{valor_dec:.2f}"
    nome_limpo = _limpar_texto(nome or "DGPerim", 25)
    cidade_limpa = _limpar_texto(cidade or "Sao Paulo", 15)

    # 26 — Merchant Account Information
    gui = _tlv("00", "br.gov.bcb.pix")
    campo_chave = _tlv("01", chave)
    campo_descricao = _tlv("02", _limpar_texto(descricao, 25)) if descricao else ""
    merchant_account = _tlv("26", gui + campo_chave + campo_descricao)

    # 62 — Additional Data Field Template (txid)
    additional_data = _tlv("62", _tlv("05", txid_usado))

    payload_sem_crc = (
        _tlv("00", "01")
        + merchant_account
        + _tlv("52", "0000")
        + _tlv("53", "986")
        + _tlv("54", valor_str)
        + _tlv("58", "BR")
        + _tlv("59", nome_limpo)
        + _tlv("60", cidade_limpa)
        + additional_data
        + "6304"
    )
    payload = payload_sem_crc + crc16(payload_sem_crc)
    return payload, txid_usado


def gerar_qr_png(payload: str, caminho: str | Path) -> Path:
    """Gera o QR Code do payload e salva como PNG. Devolve o caminho."""
    qr = qrcode.QRCode(
        error_correction=ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    imagem = qr.make_image(fill_color="black", back_color="white")
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    imagem.save(caminho)
    return caminho


def gerar_qr_bytes(payload: str):
    """Gera o QR Code e devolve um BytesIO pronto para enviar no Discord."""
    import io

    qr = qrcode.QRCode(
        error_correction=ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    imagem = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    imagem.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


def formatar_brl(valor) -> str:
    """R$ 54,00 — formato brasileiro."""
    dec = normalizar_valor(valor)
    return f"R$ {dec:.2f}".replace(".", ",")
