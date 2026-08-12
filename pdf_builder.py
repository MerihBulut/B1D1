"""B1D1 PDF Rapor Oluşturucu.

report_generator.py'den gelen AI içeriğini; öğrenci genel bilgileri, alt test
profil grafiği ve sabit alt test açıklamalarıyla birleştirip reportlab
(Platypus) kullanarak nihai PDF raporunu üretir.
"""

from __future__ import annotations

import io
import os
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from report_generator import BILISSEL_TEST_ACIKLAMALARI, DUSUNME_TEST_ACIKLAMALARI

KURUM_ADI = "Akademi Disleksi"
KURUM_ILETISIM = "www.akademidisleksi.com  ·  info@akademidisleksi.com"

# ---------------------------------------------------------------------------
# KURUMSAL KİMLİK (renkler ve logo) — hafif bir marka dokunuşu, sabit metin/
# yapı değişmez.
# ---------------------------------------------------------------------------
BRAND_NAVY = colors.HexColor("#2b388f")
BRAND_TEAL = colors.HexColor("#00b59f")
_ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
_LOGO_PATH = os.path.join(_ASSETS_DIR, "logo_acik.png")

# ---------------------------------------------------------------------------
# UNICODE FONT KAYDI
# ---------------------------------------------------------------------------
# ReportLab'ın yerleşik Helvetica/Times fontları (Base-14) Türkçe'ye özgü
# ş, ğ, ı, İ, Ş, Ğ karakterlerini İÇERMEZ; bu karakterler PDF'de sessizce
# başka bir harfe (örn. "n") dönüşür. Bunu önlemek için tam Unicode kapsamlı
# DejaVu Sans fontunu (proje içindeki fonts/ klasöründen) kaydediyoruz.
_FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
FONT_REGULAR = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
FONT_ITALIC = "DejaVuSans-Oblique"

_fonts_registered = False


def _register_fonts() -> None:
    global _fonts_registered
    if _fonts_registered:
        return
    try:
        pdfmetrics.registerFont(TTFont(FONT_REGULAR, os.path.join(_FONTS_DIR, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, os.path.join(_FONTS_DIR, "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFont(TTFont(FONT_ITALIC, os.path.join(_FONTS_DIR, "DejaVuSans-Oblique.ttf")))
        # <b>/<i> etiketlerinin Paragraph içinde doğru varyantı kullanması için.
        pdfmetrics.registerFontFamily(
            FONT_REGULAR,
            normal=FONT_REGULAR,
            bold=FONT_BOLD,
            italic=FONT_ITALIC,
            boldItalic=FONT_BOLD,
        )
        _fonts_registered = True
    except Exception as exc:
        raise RuntimeError(
            f"Unicode fontlar yüklenemedi ({_FONTS_DIR} altında DejaVuSans*.ttf bekleniyor): {exc}"
        ) from exc


def render_profile_chart(subtotals: dict[str, tuple[float, float]], title: str) -> bytes:
    """Alt test profilini gösteren bir bar chart PNG'si üretir (Kılavuz'daki profil
    grafiğine benzer biçimde: her alt test için alınan puan / maksimum puan)."""
    kisa_adlar = [ad.split(" - ")[0].replace("Alt Test ", "AT") for ad in subtotals]
    alinan_puanlar = [v[0] for v in subtotals.values()]
    maks_puanlar = [v[1] for v in subtotals.values()]

    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
    x = range(len(kisa_adlar))
    bars = ax.bar(x, alinan_puanlar, color="#2b388f", width=0.6, zorder=3)
    ax.plot(x, maks_puanlar, color="#00b59f", linestyle="--", linewidth=1.4, label="Maksimum Puan", zorder=2)

    for i, (bar, alinan) in enumerate(zip(bars, alinan_puanlar)):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + max(maks_puanlar) * 0.02,
            f"{alinan:g}",
            ha="center",
            va="bottom",
            fontsize=8,
        )

    ax.set_xticks(list(x))
    ax.set_xticklabels(kisa_adlar, rotation=30, ha="right", fontsize=8)
    ax.set_ylabel("Puan")
    ax.set_title(title, fontsize=12, fontweight="bold", color="#2b388f")
    ax.set_ylim(0, max(maks_puanlar) * 1.15 if maks_puanlar else 10)
    ax.legend(loc="upper right", fontsize=8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle=":", alpha=0.4, zorder=1)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def _get_styles():
    _register_fonts()
    styles = getSampleStyleSheet()
    for style_name in ("Normal", "Title", "Heading2", "Heading3"):
        styles[style_name].fontName = FONT_REGULAR

    styles.add(
        ParagraphStyle(
            name="B1D1Title",
            parent=styles["Title"],
            fontName=FONT_BOLD,
            fontSize=18,
            spaceAfter=6,
            alignment=TA_CENTER,
        )
    )
    styles.add(
        ParagraphStyle(
            name="B1D1Subtitle",
            parent=styles["Normal"],
            fontName=FONT_REGULAR,
            fontSize=11,
            textColor=colors.HexColor("#555555"),
            alignment=TA_CENTER,
            spaceAfter=14,
        )
    )
    styles.add(
        ParagraphStyle(
            name="B1D1Heading",
            parent=styles["Heading2"],
            fontName=FONT_BOLD,
            fontSize=13,
            textColor=BRAND_NAVY,
            spaceBefore=14,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="B1D1SubHeading",
            parent=styles["Heading3"],
            fontName=FONT_BOLD,
            fontSize=11,
            textColor=BRAND_TEAL,
            spaceBefore=10,
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="B1D1Body",
            parent=styles["Normal"],
            fontName=FONT_REGULAR,
            fontSize=10,
            alignment=TA_JUSTIFY,
            leading=14,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="B1D1Static",
            parent=styles["Normal"],
            fontName=FONT_ITALIC,
            fontSize=9.5,
            alignment=TA_JUSTIFY,
            leading=13,
            textColor=colors.HexColor("#444444"),
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="B1D1Footer",
            parent=styles["Normal"],
            fontName=FONT_REGULAR,
            fontSize=8,
            textColor=colors.HexColor("#888888"),
            alignment=TA_CENTER,
        )
    )
    return styles


def _paragraflari_ekle(story: list, metin: str, style) -> None:
    """Birden çok paragraf içeren (AI çıktısı gibi) metni, '\\n\\n' (tercihen) veya
    '\\n' ile ayrılmış her paragrafı ayrı bir Paragraph flowable olarak ekler.
    ReportLab'ın Paragraph nesnesi metin içi \\n karakterlerini otomatik paragraf
    arası boşluğa çevirmediği için bu bölme elle yapılır."""
    metin = (metin or "").strip()
    if not metin:
        return
    parcalar = [p.strip() for p in metin.split("\n\n") if p.strip()]
    if len(parcalar) <= 1:
        parcalar = [p.strip() for p in metin.split("\n") if p.strip()]
    for parca in parcalar:
        story.append(Paragraph(parca, style))


def _genel_bilgiler_tablosu(genel_bilgiler: dict[str, Any], battery_title: str, styles) -> Table:
    uygulama_tarihi = genel_bilgiler.get("uygulama_tarihi")
    uygulama_tarihi_str = str(uygulama_tarihi) if uygulama_tarihi else "-"

    label_style = ParagraphStyle(
        name="B1D1TableLabel", fontName=FONT_BOLD, fontSize=9.5, leading=12, textColor=BRAND_NAVY,
    )
    value_style = ParagraphStyle(name="B1D1TableValue", fontName=FONT_REGULAR, fontSize=9.5, leading=12)

    def _lbl(metin: str) -> Paragraph:
        return Paragraph(metin, label_style)

    def _val(metin: str) -> Paragraph:
        return Paragraph(metin, value_style)

    veriler = [
        [_lbl("Öğrenci Adı/Soyadı:"), _val(genel_bilgiler.get("ogrenci_ad", "") or "-"),
         _lbl("Sınıfı:"), _val(genel_bilgiler.get("ogrenci_sinif", "") or "-")],
        [_lbl("Yaşı:"), _val(str(genel_bilgiler.get("ogrenci_yas", "") or "-")),
         _lbl("Uygulama Tarihi:"), _val(uygulama_tarihi_str)],
        [_lbl("Uygulayan:"), _val(genel_bilgiler.get("uygulayan_ad", "") or "-"),
         _lbl("Uygulama Süresi:"), _val(f"{genel_bilgiler.get('uygulama_suresi', '') or '-'} dakika")],
    ]
    tbl = Table(veriler, colWidths=[3.7 * cm, 4.8 * cm, 3.7 * cm, 4.8 * cm])
    tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ]
        )
    )
    return tbl


def build_pdf(
    battery_key: str,
    battery_title: str,
    genel_bilgiler: dict[str, Any],
    subtotals: dict[str, tuple[float, float]],
    ai_content: dict[str, Any],
    chart_png: bytes,
) -> bytes:
    """Tam bir B1D1 alt bataryası raporunu reportlab Platypus ile PDF olarak üretir.

    Sayfalar: Başlık + genel bilgiler + profil grafiği -> her alt test için
    (statik açıklama + puan + AI yorumu + öneri) -> Sonuç ve Öneriler sayfası.
    """
    aciklamalar = BILISSEL_TEST_ACIKLAMALARI if battery_key == "bilissel" else DUSUNME_TEST_ACIKLAMALARI
    styles = _get_styles()
    toplam_alinan = sum(v[0] for v in subtotals.values())
    toplam_maks = sum(v[1] for v in subtotals.values())

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=1.8 * cm,
        bottomMargin=1.6 * cm,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
    )

    def _footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(FONT_REGULAR, 8)
        canvas.setFillColor(colors.HexColor("#888888"))
        canvas.drawCentredString(A4[0] / 2, 1.0 * cm, f"{KURUM_ADI}  —  {KURUM_ILETISIM}")
        canvas.drawRightString(A4[0] - 1.8 * cm, 1.0 * cm, f"Sayfa {_doc.page}")
        canvas.restoreState()

    story = []

    if os.path.exists(_LOGO_PATH):
        logo_img = Image(_LOGO_PATH, width=5.5 * cm, height=2.1 * cm)
        logo_img.hAlign = "CENTER"
        story.append(logo_img)
    else:
        story.append(Paragraph(KURUM_ADI, styles["B1D1Title"]))
    story.append(Paragraph(battery_title, styles["B1D1Subtitle"]))
    story.append(Spacer(1, 6))
    story.append(_genel_bilgiler_tablosu(genel_bilgiler, battery_title, styles))
    story.append(Spacer(1, 8))

    basvuru_nedeni = (genel_bilgiler.get("basvuru_nedeni") or "").strip()
    if basvuru_nedeni:
        story.append(Paragraph("Başvuru Nedeni", styles["B1D1SubHeading"]))
        story.append(Paragraph(basvuru_nedeni, styles["B1D1Body"]))

    uygulayici_gozlemi = (genel_bilgiler.get("uygulayici_gozlemi") or "").strip()
    if uygulayici_gozlemi:
        story.append(Paragraph("Uygulayıcı Gözlemi", styles["B1D1SubHeading"]))
        story.append(Paragraph(uygulayici_gozlemi, styles["B1D1Body"]))

    story.append(Spacer(1, 10))
    story.append(Paragraph("Alt Test Profili", styles["B1D1SubHeading"]))
    img_buf = io.BytesIO(chart_png)
    story.append(Image(img_buf, width=16.5 * cm, height=7.7 * cm))
    story.append(
        Paragraph(
            f"<b>Batarya Genel Toplamı: {toplam_alinan:g} / {toplam_maks:g}</b>",
            styles["B1D1Body"],
        )
    )
    story.append(PageBreak())

    alt_test_sonuclari = ai_content.get("alt_testler", {})
    for test_adi, (alinan, maks) in subtotals.items():
        story.append(Paragraph(test_adi, styles["B1D1Heading"]))
        story.append(Paragraph(aciklamalar.get(test_adi, ""), styles["B1D1Static"]))
        story.append(Paragraph(f"<b>Puan: {alinan:g} / {maks:g}</b>", styles["B1D1Body"]))

        sonuc = alt_test_sonuclari.get(test_adi, {})
        yorum = (sonuc.get("yorum") or "").strip()
        oneri = (sonuc.get("oneri") or "").strip()
        _paragraflari_ekle(story, yorum, styles["B1D1Body"])
        if oneri:
            story.append(Paragraph(f"<b>Öneri:</b> {oneri}", styles["B1D1Body"]))
        story.append(Spacer(1, 4))

    story.append(PageBreak())
    story.append(Paragraph("SONUÇ ve ÖNERİLER", styles["B1D1Heading"]))
    story.append(
        Paragraph(
            f"<b>{battery_title} Genel Toplam Puanı: {toplam_alinan:g} / {toplam_maks:g}</b>",
            styles["B1D1Body"],
        )
    )
    sonuc_metni = (ai_content.get("sonuc_ve_oneriler") or "").strip()
    _paragraflari_ekle(story, sonuc_metni, styles["B1D1Body"])

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    buf.seek(0)
    return buf.getvalue()
