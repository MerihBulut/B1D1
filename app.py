import os
import random
import re
from datetime import date

import streamlit as st
import pandas as pd

# ---------------------------------------------------------------------------
# KURUMSAL KİMLİK (Akademi Disleksi / B1D1) — renkler ve logo dosyaları
# ---------------------------------------------------------------------------
BRAND_NAVY = "#2b388f"
BRAND_TEAL = "#00b59f"
_ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
_LOGO_ACIK = os.path.join(_ASSETS_DIR, "logo_acik.png")
_AMBLEM_ACIK = os.path.join(_ASSETS_DIR, "amblem_acik.png")

st.set_page_config(
    page_title="B1D1 Rapor Oluşturucu",
    page_icon=_AMBLEM_ACIK if os.path.exists(_AMBLEM_ACIK) else "🧩",
    layout="wide",
)

# Sayfa üzerindeki ince kurumsal dokunuşlar (bölücü çizgiler, metric değerleri
# vb. turkuaz/lacivert vurgu) — radikal bir tema değişikliği değil, hafif bir
# renk dokunuşu.
st.markdown(
    f"""
    <style>
    hr {{ background-color: {BRAND_TEAL} !important; opacity: 0.6; }}
    div[data-testid="stMetricValue"] {{ color: {BRAND_NAVY}; }}
    </style>
    """,
    unsafe_allow_html=True,
)

header_logo_col, header_text_col = st.columns([1, 5])
with header_logo_col:
    if os.path.exists(_LOGO_ACIK):
        st.image(_LOGO_ACIK, width=180)
with header_text_col:
    st.markdown(
        f"<h2 style='color:{BRAND_NAVY}; margin-bottom:0;'>Değerlendirme ve Raporlama Sistemi</h2>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Bilişsel Değerlendirme ve Düşünme Stratejileri Gözlem Bataryası - "
        "Uygulama Kılavuzu Puanlama Kriterlerine göre veri giriş formu."
    )


def item(label, max_p, step=0.25, group=None, hint=None):
    """Tek bir madde/soru için puan+açıklama alanı tanımı."""
    return {"label": label, "max": float(max_p), "step": float(step), "group": group, "hint": hint}


# ---------------------------------------------------------------------------
# BİLİŞSEL DEĞERLENDİRME GÖZLEM BATARYASI (10 Alt Test - Her alt test maks. 10 puan)
# Kaynak: Kılavuz, "Puanlama Kriterleri" bölümü (s.21-31)
# ---------------------------------------------------------------------------
BILISSEL_TESTLER = {
    "Alt Test 1 - El-Göz Koordinasyonu (EGK)": [
        item("Soru 1", 2, hint="Hatasız (kalem kalkmadan/çizgiye dokunmadan/geri dönmeden): 2p; ≤4 hata: 1p; >4 hata: 0p"),
        item("Soru 2", 2, hint="Tüm sayılar doğru birleştirilirse (yıldız oluşur): 2p; en fazla 4 sayı: 1p; <4 sayı: 0p"),
        item("Soru 3", 3, hint="Hatasız: 3p; ≤2 hata: 2p; 3-4 hata: 1p; >4 hata: 0p"),
        item("Soru 4", 3, hint="3 sap doğru çizim: 3p; 2 sap: 2p; 1 sap: 1p"),
    ],
    "Alt Test 2 - Şekil-Zemin Algısı (ŞZ)": [
        item("Soru 1", 2, hint="Her doğru cevap 0,5p (maks 2p); tüm şekiller işaretlenirse 0p"),
        item("Soru 2", 2, hint="5 üçgen işaretli: 2p; 2-4 üçgen: 1p; <2 üçgen veya tümü işaretli: 0p"),
        item("Soru 3", 4, hint="Her doğru kız 0,5p; 3 ev tam doğru: 2p; 2 ev: 1p; 1 ev: 0p; tümü işaretli: 0p"),
        item("Soru 4", 2, hint="4-5 yaprak işaretli: 2p; 4'ten az (her biri): 0,5p; tümü işaretli: 0p"),
    ],
    "Alt Test 3 - Şekil Değişmezliği (ŞD)": [
        item("Soru 1", 2, hint="Her işaretlenmiş 'A' için 0,5p (toplam 4 tane A var)"),
        item("Soru 2", 3, hint="Her işaretlenmiş üçgen için 1p (toplam 3 üçgen var)"),
        item("Soru 3", 2, hint="Her işaretlenmiş dikdörtgen için 1p"),
        item("Soru 4", 3, hint="Doğru işaretlenmiş her şekil için 0,5p (toplam 6 kalp var)"),
    ],
    "Alt Test 4 - Mekansal Konum (MK)": [
        item("Soru 1", 1, hint="a) yanında  b) içinde - her doğru cevap 0,5p"),
        item("Soru 2", 1, hint="Evin doğru çizimi için 1p"),
        item("Soru 3", 2, hint="2 göz + 2 kulak: 2p; doğru dış hat + 2 göz veya kulak: 1p"),
        item("Soru 4", 2, hint="Doğru cevaplar 2 / 1-5 / 3 / 4: tümü doğru 2p; 2-4 doğru 1p; <2 doğru 0p"),
        item("Soru 5a", 2, group="Soru 5 (i - ii)", hint="Her doğru yanıt için 0,5p"),
        item("Soru 5b", 2, group="Soru 5 (i - ii)", hint="Her doğru yanıt için 0,5p"),
    ],
    "Alt Test 5 - Uzamsal İlişkiler (Uİ)": [
        item("Soru 1", 2, hint="a) Sandalye  b) Sandalye - her doğru cevap 1p"),
        item("Soru 2", 5, hint="a) Yeşil b) Mavi c) Sol d) Sol e) Kırmızı - her doğru cevap 1p"),
        item("Soru 3", 3, hint="3 desen doğru kopyalandı: 3p; 2 desen: 2p; 1 desen: 1p"),
    ],
    "Alt Test 6 - İşitsel Algı (İA)": [
        item("Soru 1", 1, hint="a) 4  b) 7 - her doğru cevap 0,5p"),
        item("Soru 2", 2, hint="Ses tanıma/uygulama sırası - her doğru cevap 0,5p"),
        item("Soru 3", 3, hint="5 doğru: 3p; 4 doğru: 2p; 3 doğru: 1p; ≤2 doğru: 0p"),
        item("Soru 4", 2, hint="Doğru cevaplar: kar, maç, kin, tren - her doğru 0,5p"),
        item("Soru 5a", 1, group="Soru 5 (a - b)", hint="Her doğru cevap için 0,5p"),
        item("Soru 5b", 1, group="Soru 5 (a - b)", hint="Her doğru cevap için 0,5p"),
    ],
    "Alt Test 7 - Bilişsel Beceriler (BY)": [
        item("Soru 1", 1, hint="Doğru cevaplar: kaya, elif - her doğru cevap 0,5p"),
        item("Soru 2", 1, hint="Doğru cevaplar: 0826 / 3107 - her doğru cevap 0,5p"),
        item("Soru 3", 2, hint="Tüm isimler doğru gruplandı: 2p; en az 1 doğru grup: 1p"),
        item("Soru 4", 1, hint="Grup sayısı 3 ise 1p"),
        item("Soru 5", 5, hint="Her doğru cevap için 0,5p"),
    ],
    "Alt Test 8 - Hafıza (B)": [
        item("Soru 1", 3, hint="Doğru cevaplar: mezura/cetvel, terazi, termometre - her doğru 1p"),
        item("Soru 2", 2, hint="2 veya daha fazla doğru cevap: 2p; 1 doğru cevap: 1p"),
        item("Soru 3", 5, hint="Buz-Su, Ekmek-Un, Ayna-Cam, Kumaş-Pamuk, Düdüklü tencere-Çelik - her doğru 1p"),
    ],
    "Alt Test 9 - Alıcı Dil (AD)": [
        item("Soru 1", 4, hint="Doğru cevaplar: 1) futbol 2) yanlış 3) b 4) a - her doğru cevap 1p"),
        item("Soru 2", 2, hint="Her doğru cevap için 0,5p"),
        item("Soru 3", 2, hint="Her doğru cevap için 0,5p"),
        item("Soru 4", 2, hint="Her doğru cevap için 0,5p"),
    ],
    "Alt Test 10 - İfade Edici Dil (İED)": [
        item("Soru 1", 2, hint="Kurallı anlamlı cümle: 0,5p; kuralsız ama anlamlı kelimelerle: 0,25p (4 cümle)"),
        item("Soru 2", 2, hint="Her doğru cevap için 0,5p"),
        item("Soru 3", 6, hint="6+ hatasız cümle: 6p ... 1 hatasız cümle: 1p; sadece kelime (en az 6): 1p; <6 kelime: 0p"),
    ],
}

# ---------------------------------------------------------------------------
# DÜŞÜNME STRATEJİLERİ GÖZLEM BATARYASI (4 Alt Test - Her alt test maks. 25 puan)
# Kaynak: Kılavuz, "Puanlama Kriterleri" bölümü (s.53-59)
# ---------------------------------------------------------------------------
# NOT: Kılavuzun D1 "Puanlama Kriterleri" bölümünde (s.53-60) her SORU (İtem No)
# TEK bir maksimum puana sahiptir; "Alt Madde no" sütunu o tek puanın NASIL
# hesaplanacağını gösteren bir iç kriterdir, ayrı ayrı girilecek bağımsız bir
# alan değildir. Gerçek uygulamalarda kullanılan puantaj çizelgeleri de her
# soru için TEK bir puan içerir. Bu nedenle burada (önceki bir sürümden farklı
# olarak) her alt test madde/alt-madde düzeyine BÖLÜNMEMİŞ, doğrudan kılavuzun
# "İtem No" düzeyinde tutulmuştur; alt madde kırılımı sadece "hint" içinde
# eğitimciye hesaplama yardımı olarak sunulur.
DUSUNME_TESTLER = {
    "Alt Test 1 - Bellek": [
        item("Soru 1", 5, step=1, hint="Kuş/Uçak, Su/Göl, Yatak/Minder, Ateş/Gaz, Bulutlar - her alt madde 1p"),
        item("Soru 2", 5, step=1, hint="5 alt madde, her doğru cevap 1p"),
        item("Soru 3", 5, step=1, hint="5 alt madde, her doğru cevap 1p"),
        item("Soru 4", 5, step=1, hint="5 alt madde, her doğru cevap 1p"),
        item("Soru 5", 5, step=1, hint="Çiçek, Kuş, Mango, Bulut, Fil - her doğru cevap 1p"),
    ],
    "Alt Test 2 - Kavram Formasyonu": [
        item("Soru 1", 8, step=1,
             hint="4 çift (Örnek: At-Tay): Kahve-Sıvı, Su-Mavi, Ağaç-Büyük, Tabak-Ekmek; her doğru çift 2p; "
                  "aynı soruda 1 ek yanlış çift daha işaretlenirse o çiftin puanı 2-1=1p olur; birden fazla "
                  "yanlış cevap için 0p (Maks 8p)"),
        item("Soru 2", 5, step=0.5,
             hint="A) Doğru yanıtlar 1-2-4 (Maks 3p; her eksik cevap -0,5p; tümü işaretlenirse 0p) — "
                  "B) 1-2-4 ve 'uçabilir' (Maks 2p; her doğru 0,5p, her ek yanlış -0,5p)"),
        item("Soru 3", 5, step=0.5,
             hint="A) Doğru yanıtlar 2-4 (Maks 2p; her eksik cevap -0,5p) — "
                  "B) 2-4 ve 'hayvan' (Maks 3p; her yanlış yanıt -0,5p)"),
        item("Soru 4", 2, step=0.5, hint="Doğru yanıtlar: 1-2-3; 3'ü de işaretli 2p; her eksik/hatalı şık -0,5p; tümü işaretli 0p"),
        item("Soru 5", 2, step=0.5, hint="Doğru yanıtlar: 2-4; her eksik/hatalı cevap -0,5p; tümü işaretli 0p"),
        item("Soru 6", 3, step=1,
             hint="A) 'Hafif / ağır değil' doğruysa 1p — B) Kağıt, tahta, plastik, poşet vb.; her yanlış yanıt -1p (Maks 3p)"),
    ],
    "Alt Test 3 - Akıl Yürütme": [
        item("Soru 1", 2, step=1, hint="Hasta/rahatsız/ateşli/halsiz vb. doğruysa 2p"),
        item("Soru 2", 4, step=1, hint="Kırmızı (en ağır) + Yeşil (en hafif); her doğru cevap 2p (Maks 4p)"),
        item("Soru 3", 4, step=1, hint="Anıl (en uzun) + Sinan (en kısa); her doğru cevap 2p (Maks 4p)"),
        item("Soru 4", 2, step=1, hint="Yağışlı/yağmurlu doğruysa 2p"),
        item("Soru 5", 2, step=1, hint="Havası/iklimi serindir doğruysa 2p"),
        item("Soru 6", 4, step=1, hint="Doğru cevaplar: 6, 15, 4, 4; her doğru cevap 1p (Maks 4p)"),
        item("Soru 7", 2, step=1, hint="Doğru cevaplar: 18, 38; her doğru cevap 1p (Maks 2p)"),
        item("Soru 8", 5, step=0.5,
             hint="A) Cips, börek, köfte (Maks 3p; her yanlış -0,5p, tümü işaretli 0p) — "
                  "B) 'Şekerli olanları yiyemez, şekersiz olanları yiyebilir' türü açıklama (Maks 2p)"),
    ],
    "Alt Test 4 - Problem Çözme": [
        item("Soru 1", 2, step=0.5, hint="Komşudan ödünç alma / ıslanarak ya da araçla gitme / şemsiye paylaşma vb."),
        item("Soru 2", 2, step=0.5, hint="Mantıklı bir zaman planı (gece/sabah erken kalkma vb.)"),
        item("Soru 3", 5, step=0.5,
             hint="A) Doğru cevap: Karanfil (Maks 2p) — B) 'Çünkü kokusu güzeldir' türü açıklama (Maks 3p)"),
        item("Soru 4", 5, step=0.5, hint="Doğru cevaplar: 14, 12, 49, 5, 13; her doğru cevap 1p (Maks 5p)"),
        item("Soru 5", 2, step=0.5, hint="Doğru cevap: 8 TL"),
        item("Soru 6", 2, step=0.5, hint="8 cm'lik kareden 2x1 cm'lik parça kesme mantığı"),
        item("Soru 7", 7, step=0.5,
             hint="Üçgen: 4 parçaya bölen her çizim 0,5p (Maks 2p) — Kare: uygun bölünmüş her kare 1p (Maks 5p)"),
    ],
}


def render_battery(battery_key, tests_dict):
    """Bir bataryadaki tüm alt testleri (expander) ve maddeleri (puan+açıklama) çizer.
    Geri dönüş: (subtotals, detayli_veri)
      subtotals: {alt_test_adi: (alinan_puan, maks_puan)}
      detayli_veri: {alt_test_adi: [{"label", "group", "puan", "max", "aciklama"}, ...]}
    detayli_veri, AI rapor motoruna madde bazlı ham veri sağlamak için toplanır.
    """
    subtotals = {}
    detayli_veri = {}
    for test_adi, sorular in tests_dict.items():
        toplam_max = sum(s["max"] for s in sorular)
        madde_verileri = []
        with st.expander(f"{test_adi}  —  Maks. {toplam_max:g} puan"):
            alinan_toplam = 0.0
            last_group = None
            for soru in sorular:
                if soru["group"] is not None and soru["group"] != last_group:
                    st.markdown(f"**{soru['group']}**")
                last_group = soru["group"] if soru["group"] is not None else None

                col1, col2 = st.columns([1, 2])
                puan_key = f"{battery_key}_{test_adi}_{soru['label']}_p"
                aciklama_key = f"{battery_key}_{test_adi}_{soru['label']}_a"
                with col1:
                    puan = st.number_input(
                        f"{soru['label']} (Maks: {soru['max']:g}p)",
                        min_value=0.0,
                        max_value=soru["max"],
                        step=soru["step"],
                        key=puan_key,
                        help=soru["hint"],
                    )
                with col2:
                    aciklama = st.text_area(
                        f"{soru['label']} - Açıklama (Gözlem)",
                        key=aciklama_key,
                        placeholder=(
                            "Kısa bir not da yeterlidir (örn. 'hızlı', 'tekrar', "
                            "'silgi', 'b-d karıştırdı')."
                        ),
                        height=68,
                    )
                alinan_toplam += puan
                madde_verileri.append(
                    {
                        "label": soru["label"],
                        "group": soru["group"],
                        "puan": puan,
                        "max": soru["max"],
                        "aciklama": aciklama.strip() if aciklama else "",
                    }
                )
            st.divider()
            st.caption(f"Alt Test Toplamı: **{alinan_toplam:g} / {toplam_max:g}**")
        subtotals[test_adi] = (alinan_toplam, toplam_max)
        detayli_veri[test_adi] = madde_verileri
    return subtotals, detayli_veri


def show_profile_chart(subtotals, title):
    import altair as alt

    kisa_adlar = [ad.split(" - ")[0].replace("Alt Test ", "AT") for ad in subtotals]
    puanlar = [v[0] for v in subtotals.values()]
    df = pd.DataFrame({"Alt Test": kisa_adlar, "Puan": puanlar})
    st.markdown(f"**{title}**")
    # st.bar_chart, kategorik ekseni varsayılan olarak ALFABETİK sıralıyor
    # (AT1, AT10, AT2, ...). Girdi sırasını (AT1..AT10) korumak için Altair'i
    # doğrudan kullanıp x eksenine "sort=kisa_adlar" veriyoruz.
    chart = (
        alt.Chart(df)
        .mark_bar(color=BRAND_NAVY)
        .encode(
            x=alt.X("Alt Test", sort=kisa_adlar, title=None),
            y=alt.Y("Puan", title="Puan"),
        )
    )
    st.altair_chart(chart, width="stretch")


# ---------------------------------------------------------------------------
# TEST/GELİŞTİRME: ÖRNEK & RASTGELE DOLDURMA
# (Sadece formu hızlıca test etmek için; gerçek değerlendirmede kullanılmaz.
# session_state, ilgili widget'lar oluşturulmadan ÖNCE doldurulduğu için
# widget'lar bu değerleri kendi başlangıç değeri olarak alır.)
# ---------------------------------------------------------------------------
def _round_to_step(value: float, step: float, max_p: float) -> float:
    step = step if step and step > 0 else 0.25
    n = round(value / step)
    rounded = max(0.0, min(max_p, n * step))
    return round(rounded, 2)


def _distribute_subtotal(sorular: list[dict], target_toplam: float) -> dict[str, float]:
    """Bir alt testin toplam puanını, maddeler arasında maks. puanlarıyla
    orantılı biçimde dağıtır (sadece hızlı test verisi üretmek için;
    gerçek madde bazlı puanları temsil etmez)."""
    toplam_max = sum(s["max"] for s in sorular)
    if toplam_max <= 0:
        return {s["label"]: 0.0 for s in sorular}
    return {
        s["label"]: _round_to_step(target_toplam * (s["max"] / toplam_max), s["step"], s["max"])
        for s in sorular
    }


def _fill_battery_exact(battery_key: str, tests_dict: dict, madde_verisi: dict) -> None:
    """Her madde için TAM olarak verilen (puan, açıklama) çiftini session_state'e
    yazar. Gerçek bir uygulamadan alınan madde bazlı puanlama çizelgesi olduğunda
    (oranlı dağıtım YERİNE) bu fonksiyon kullanılmalıdır."""
    for test_adi, sorular in tests_dict.items():
        veri = madde_verisi.get(test_adi, {})
        for soru in sorular:
            puan_key = f"{battery_key}_{test_adi}_{soru['label']}_p"
            aciklama_key = f"{battery_key}_{test_adi}_{soru['label']}_a"
            puan, aciklama = veri.get(soru["label"], (0.0, ""))
            st.session_state[puan_key] = float(puan)
            st.session_state[aciklama_key] = aciklama


def _fill_battery_state(
    battery_key: str,
    tests_dict: dict,
    target_subtotals: dict | None = None,
    ornek_notlar: dict | None = None,
    randomize: bool = False,
    not_havuzu: list | None = None,
    not_olasiligi: float = 0.55,
) -> None:
    # Rastgele doldururken, her maddeyi TAMAMEN bağımsız rastgele puanlamak yerine
    # (gerçekçi olmayan, "gürültülü" bir profil oluşturur) önce bataryanın geneli
    # için tek bir "genel seviye" seçilir; her alt test bu genel seviyenin
    # etrafında hafif sapmayla (gerçek bir öğrencinin profiline benzer, tutarlı
    # bir örüntü oluşturacak şekilde) puanlanır.
    genel_seviye = random.uniform(0.35, 0.9) if randomize else None
    for test_adi, sorular in tests_dict.items():
        if randomize:
            alt_test_seviyesi = min(1.0, max(0.05, genel_seviye + random.uniform(-0.15, 0.15)))
            puanlar = {}
            for s in sorular:
                ham_puan = s["max"] * alt_test_seviyesi * random.uniform(0.7, 1.3)
                puanlar[s["label"]] = _round_to_step(ham_puan, s["step"], s["max"])
        else:
            target = (target_subtotals or {}).get(test_adi, 0.0)
            puanlar = _distribute_subtotal(sorular, target)
        for soru in sorular:
            puan_key = f"{battery_key}_{test_adi}_{soru['label']}_p"
            aciklama_key = f"{battery_key}_{test_adi}_{soru['label']}_a"
            st.session_state[puan_key] = puanlar[soru["label"]]
            not_metni = ""
            if ornek_notlar and test_adi in ornek_notlar:
                not_metni = ornek_notlar[test_adi].get(soru["label"], "")
            elif randomize and not_havuzu and random.random() < not_olasiligi:
                not_metni = random.choice(not_havuzu)
            st.session_state[aciklama_key] = not_metni


# --- "Örnek Doldur" için gerçek bir uygulamadan alınan veri (İsmail Bür -
# Barış Can Gür tarafından uygulanan Bilişsel Değerlendirme ve Düşünme
# Stratejileri gözlem bataryaları; genel bilgiler her iki bataryada da ortak
# olduğundan Bilişsel Değerlendirme uygulamasının bilgileri kullanılmıştır). ---
_ORNEK_GENEL_BILGILER = {
    "ogrenci_ad": "İsmail Bür 3",
    "ogrenci_sinif": "5",
    "ogrenci_yas": 11,
    "uygulayan_ad": "Barış Can Gür",
    "uygulama_tarihi": date(2026, 8, 7),
    "uygulama_suresi": 50,
    "basvuru_nedeni": (
        "Okuma yazma konusunda zorlanıyor. Okula başladığında ablasıyla kaçmak "
        "istiyordu ve gidiyordu. Lise öğrencilerinin peşine takıldığı ile ilgili "
        "(muhtemelen) hayali bir düşüncesi vardı. İkinci dönem itibarıyla bu "
        "konularla ilgili sıkıntısı kalmadı. Aile kabullenmekte çok zorlandı ve "
        "beşinci sınıfta tanılandı. Bazı matematiksel becerilerde ya da fenle "
        "ilgili konularda yorum yapabilir ve/veya başarılı olabilir. Zaman zaman "
        "şaşırtabilir."
    ),
    "uygulayici_gozlemi": (
        "Öğrenci tüm değerlendirme süresince dışsal motivatöre ihtiyaç duymamış "
        "ve içsel motivasyonunu oluşturup gayretli bir şekilde çalışmaya devam "
        "edebilmiştir. Öğrenci okuma ve yazma becerilerinde oldukça zorlandığından "
        "bazı alt test veya sorular/cevaplar uygulayıcı tarafından okunmuş veya "
        "yazılmıştır. Konu edilen sorular/cevaplar notlar kısmında belirtilmiştir."
    ),
}

# Gerçek madde bazlı puanlama çizelgesinden (İsmail Bür - B1 Bilişsel
# Değerlendirme Gözlem Formu ve Puanları) BİREBİR alınmıştır: {soru_label: (puan, gözlem_yorumu)}.
_ORNEK_BILISSEL_MADDE_VERISI = {
    "Alt Test 1 - El-Göz Koordinasyonu (EGK)": {
        "Soru 1": (0, "Yönerge tekrarı almamıştır, yönergeye aykırı olarak görevi tamamlamıştır ve işlem hızının düşük olduğu gözlemlenmiştir."),
        "Soru 2": (2, "Yönergeye uygun şekilde çizimini yapmıştır ve \"yıldız\" oluştuğunu belirtmiştir."),
        "Soru 3": (0, "Bu soruda oldukça zorlanmış, yavaş bir şekilde çizimini yapmasına rağmen yönergeye aykırı olacak şekilde \"kalemi kaldırma\" ve \"çizgiye dokunma\" hataları yapmıştır."),
        "Soru 4": (3, "Çiçeklerin farklı cinste çiçekler olduğunu, bu yüzden ayrı ayrı üç sap çizdiğini net bir şekilde ifade etmiştir."),
    },
    "Alt Test 2 - Şekil-Zemin Algısı (ŞZ)": {
        "Soru 1": (2, "Hızlı ve kararlı olduğu gözlemlenmiştir."),
        "Soru 2": (2, "Hızlı ve kararlı olduğu gözlemlenmiştir."),
        "Soru 3": (4, "Yönerge tekrarına ihtiyaç duymadan ancak yavaş ve titiz çalışarak görevi tamamlamıştır."),
        "Soru 4": (0, "Görevi tamamladıktan sonra yanlış işaretlediği çiçeği fark etti ve \"yaprağa benzetmişler belki de yapraktır\" diyerek düzeltmek istememiştir."),
    },
    "Alt Test 3 - Şekil Değişmezliği (ŞD)": {
        "Soru 1": (2, "Yönerge tekrarı aldı, \"ters olanları da mı işaretleyeceğim?\" diye sordu."),
        "Soru 2": (3, "Hızlıydı."),
        "Soru 3": (1, "Yönerge tekrarı aldı. \"En az\" ibaresini \"bir tane olmalı\" şeklinde yönergeye aykırı olarak anlayarak görevi tamamladı."),
        "Soru 4": (3, "Hızlıydı."),
    },
    "Alt Test 4 - Mekansal Konum (MK)": {
        "Soru 1": (1, "Öğrencinin kendi yazısıdır. Cümleler uygulayıcı tarafından okunmuştur."),
        "Soru 2": (1, "Hızlıydı."),
        "Soru 3": (2, "Çizilen yüzün cinsiyetinin bir kız olduğunu belirtmiştir."),
        "Soru 4": (1, "Yön becerilerinde oldukça zorlandığı gözlemlenmiştir. Yoğun olarak b-d karıştırma hataları yaptığı da ek olarak gözlemlenmektedir."),
        "Soru 5a": (2, "1. Madde: Bu aşamada fazla zorlanmamış ancak işlem hızının düşük olduğu gözlemlenmiştir."),
        "Soru 5b": (0.5, "2. Madde: Bu aşamada ise oldukça zorlanmıştır. Bir kez silgi talep etmiş ancak yeni çizimini de yanlış çizmiştir."),
    },
    "Alt Test 5 - Uzamsal İlişkiler (Uİ)": {
        "Soru 1": (1, "Öğrencinin yazısıdır. Yön becerilerinde oldukça zorlandığı gözlemlenmiştir."),
        "Soru 2": (3, "Öğrencinin yazısıdır. Sözel-uzamsal ilişki becerilerinde oldukça zorlandığı gözlemlenmiştir."),
        "Soru 3": (3, "Bir kez silgi kullanmıştır. Bu görevde de işlem hızının düşük olduğu gözlemlenmiştir."),
    },
    "Alt Test 6 - İşitsel Algı (İA)": {
        "Soru 1": (0.5, "A yönergesinde fazladan bir alkış sesi saymıştır. B yönergesinde ise kafasıyla ritim tutarak saymış ve doğru sayıyı bulmuştur."),
        "Soru 2": (1, "Uyarıcıların sırasını karıştırmıştır. İşitsel kısa süreli bellek becerilerinde zorlandığı gözlemlenmiştir."),
        "Soru 3": (3, "Bu görevde zorlanmamıştır. Hızlı ve kararlı olduğu gözlemlenmiştir."),
        "Soru 4": (1, "Uyaklı kelimeler için farkındalık düzeyinin düşük olduğu gözlemlenmiştir."),
        "Soru 5a": (0, "(a) Yönerge tekrarına ihtiyaç duymuştur. Oldukça zorlanmış ve görevi tamamlayamamıştır. Öğrencinin yazısıdır."),
        "Soru 5b": (0.5, "(b) Yönerge tekrarına ihtiyaç duymuştur. Oldukça zorlanmış ve yalnızca bir kelime yazabilmiştir. Öğrencinin yazısıdır."),
    },
    "Alt Test 7 - Bilişsel Beceriler (BY)": {
        "Soru 1": (0.5, "İlk kelimeyi doğru yazmış, ancak ikinci kelimede kelimeyi tersten okumaya çalışmış, okurken son iki harfi düz okumuş ve düz şekilde yazmıştır."),
        "Soru 2": (0.5, "İlk sayıda ikili olacak şekilde yalnızca basamakları yer değiştirmiştir. İkinci sayıyı doğru yazmıştır."),
        "Soru 3": (2, "Bu görevde zorlanmamıştır. Hızlı bir şekilde tamamlamıştır. Öğrencinin yazısıdır."),
        "Soru 4": (1, "Bu görevde de zorlanmamıştır. Hızlı bir şekilde tamamlamıştır."),
        "Soru 5": (5, "Bu görevde hata yapmamıştır. Fazla vakit kaybetmeden benzer yönleri bulabilmiştir. Öğrencinin yazısıdır."),
    },
    "Alt Test 8 - Hafıza (B)": {
        "Soru 1": (1, "Uyaranlar uygulayıcı tarafından okunmuştur. Kelime bilgisinin zayıf olduğu gözlemlenmiştir."),
        "Soru 2": (2, "Bu görevde oldukça yavaş olduğu dikkat çekmiştir."),
        "Soru 3": (5, "Bu görevde hızlı ve yüksek bir performans göstermiştir."),
    },
    "Alt Test 9 - Alıcı Dil (AD)": {
        "Soru 1": (3, "Metin uygulayıcı tarafından okunmuştur. Dikkatlice dinlemiştir. Hata yapmamıştır."),
        "Soru 2": (1, "Bu görevde 10 dakika süre kullanmıştır. Kelime bulmakta oldukça zorlanmıştır."),
        "Soru 3": (1, "Hızlıca cevapladığı gözlemlenmiştir. Öğrencinin yazısıdır."),
        "Soru 4": (2, "Hızlıca cevapladığı gözlemlenmiştir. Öğrencinin yazısıdır."),
    },
    "Alt Test 10 - İfade Edici Dil (İED)": {
        "Soru 1": (2, "Kendi yazmak istememiştir. Uygulayıcıdan rica etmiştir. Hızlı bir şekilde görselle ilgili cümle kurabildiği gözlemlenmiştir. Uygulayıcının yazısıdır."),
        "Soru 2": (1.5, "Cümleler uygulayıcı tarafından okunmuştur. Hızlı bir şekilde yönergeleri takip edebilmiştir. Uygulayıcının yazısıdır."),
        "Soru 3": (4, "Kendi yazmak istememiştir uygulayıcıdan rica etmiştir. Kurduğu cümleler arasında uzun süre düşünmüştür. Yalnızca son cümle öğrencinin yazısıdır."),
    },
}

# Gerçek puanlama çizelgesi + gözlem formundan (İsmail Bür - D1 Süpervizyon
# Çalışmaları İçin Örnek Uygulama Puanlama Çizelgesi ve D1 Gözlem Formu, Barış
# Can Gür) BİREBİR alınmıştır: {soru_label: (puan, gözlem_yorumu)}. DUSUNME_TESTLER
# artık kılavuzun "İtem No" düzeyinde (alt madde kırılımı olmadan) tutulduğu için
# bu puanlar herhangi bir dağıtım/varsayım YAPILMADAN, çizelgedeki "SORU NO" /
# "PUAN" değerleriyle birebir eşleşir.
_ORNEK_DUSUNME_MADDE_VERISI = {
    "Alt Test 1 - Bellek": {
        "Soru 1": (5, "İtemler uygulayıcı tarafından okundu. Cevaplar öğrenci tarafından yazıldı. Süre kaybı yaşamadan hızlı bir şekilde cevapları buldu."),
        "Soru 2": (0, "Oldukça zorlandı ve fazla süre kullandı."),
        "Soru 3": (3, "Karta 1 dakika süre ile bakarken, hangilerinin orijinal hangilerinin çizilmesi gerektiğini sordu."),
        "Soru 4": (0, "Oldukça zorlandı ve pas geçti."),
        "Soru 5": (4, "En iyi performansını bu görevde gösterdi. Karta bakarken mırıldanarak imgesel olarak figürleri ve karşılıklarını kodladığı gözlemlendi."),
    },
    "Alt Test 2 - Kavram Formasyonu": {
        "Soru 1": (6, "Örnek üzerinden konuşuldu. Fazla süre kullanarak görevi 1 yanlış ile tamamladı (3 doğru çift mevcuttur)."),
        "Soru 2": (2.5, "Tek doğru cevap olup olmadığını sordu (2 doğru, 1 eksik cevap mevcuttur)."),
        "Soru 3": (1.5, "Oldukça zorlandı. İşaretlerken emin olmadan işaretlediği gözlemlendi (1 doğru, 1 eksik cevap mevcuttur)."),
        "Soru 4": (2, "Zorlanmadı, uygun şekilde tamamladı."),
        "Soru 5": (1.5, "Metni kendi okumak istedi."),
        "Soru 6": (3, "Uygulayıcı tarafından okundu, öğrenci cevapları yazdı. \"Balık olur mu?\" diye sordu. Tamamı doğrudur."),
    },
    "Alt Test 3 - Akıl Yürütme": {
        "Soru 1": (2, "Uygulayıcı tarafından okundu (1 doğru cevap mevcuttur)."),
        "Soru 2": (0, "Uygulayıcı tarafından okundu (2 yanlış cevap mevcuttur)."),
        "Soru 3": (0, "Uygulayıcı tarafından okundu (2 yanlış cevap mevcuttur)."),
        "Soru 4": (2, "Uygulayıcı tarafından okundu (1 doğru cevap mevcuttur)."),
        "Soru 5": (0, "Uygulayıcı tarafından okundu (1 yanlış cevap mevcuttur)."),
        "Soru 6": (2, "Uygulayıcı tarafından okundu. Yönerge tekrarı aldı (2 doğru cevap mevcuttur)."),
        "Soru 7": (0, "Uygulayıcı tarafından okundu. Yönerge tekrarı aldı (2 yanlış cevap mevcuttur)."),
        "Soru 8": (3, "Uygulayıcı tarafından okundu. Yalnızca 1. alt madde (cips, börek, köfte) doğrudur."),
    },
    "Alt Test 4 - Problem Çözme": {
        "Soru 1": (2, "Soru kitapçığında öğrencinin cevabı okunaksız olduğu için altına öğrencinin cevapları uygulayıcı tarafından tekrar yazıldı (1 doğru cevap mevcuttur)."),
        "Soru 2": (0, "Soru kitapçığında öğrencinin cevabı okunaksız olduğu için altına öğrencinin cevapları uygulayıcı tarafından tekrar yazıldı (1 yanlış cevap mevcuttur)."),
        "Soru 3": (0, "Oldukça zorlandı ve fazla süre kullandı (1 yanlış ve 1 eksik cevap mevcuttur)."),
        "Soru 4": (3, "Kağıdın boşluklarına işlemler yaptı (3 doğru cevap mevcuttur)."),
        "Soru 5": (2, "Kağıdın boşluklarına işlemler yaptı (1 doğru cevap mevcuttur)."),
        "Soru 6": (0, "Soru kitapçığında öğrencinin cevabı okunaksız olduğu için altına öğrencinin cevapları uygulayıcı tarafından tekrar yazıldı (1 yanlış cevap mevcuttur)."),
        "Soru 7": (1, "1. Madde (Üçgen): Orijinal olan üçgeni de sayarak 4 parçaya böldüğünü belirtti. 2. Madde (Kare): Önce hepsini + şeklinde böldü, sonra yönergeyi tekrar sordu, aynı böldüklerini sildi, ancak sonra pas geçti (Kare puanı: 0)."),
    },
}

_RASTGELE_OGRENCI_ADLARI = [
    "Ayşe Yılmaz (Test)", "Mehmet Demir (Test)", "Zeynep Kaya (Test)",
    "Ali Şahin (Test)", "Elif Çelik (Test)",
]
_RASTGELE_UYGULAYAN_ADLARI = ["Test Eğitimci 1", "Test Eğitimci 2", "Test Eğitimci 3"]
_RASTGELE_BASVURU_METINLERI = [
    "Okuma-yazma becerilerinde akranlarına göre gecikme fark edilmiş, bu nedenle değerlendirmeye yönlendirilmiştir.",
    "Sınıf öğretmeni matematik ve dikkat ile ilgili gözlemlerini paylaşmış, aile de benzer güçlükleri evde fark etmiştir.",
    "Okuma hızının yaşıtlarına göre düşük olduğu belirtilmiş, kapsamlı değerlendirme talep edilmiştir.",
]
_RASTGELE_GOZLEM_METINLERI = [
    "Öğrenci değerlendirme boyunca işbirlikçi ve istekli bir tutum sergilemiştir. Bazı sorularda ek süre ve tekrar gerekmiştir.",
    "Öğrencinin dikkatinin zaman zaman dağıldığı, kısa aralarla yeniden yönlendirildiği gözlemlenmiştir.",
    "Öğrenci uzun sürelerde yorulma belirtileri göstermiş, ancak yönlendirmeyle testi tamamlamıştır.",
]
# Bilişsel Değerlendirme (B1) maddeleri görsel-motor/algısal görevler içerdiğinden
# notlar bu bağlama uygun; Düşünme Stratejileri (D1) maddeleri ise bellek/kavram/
# akıl yürütme/problem çözme gibi sözel-bilişsel görevler içerdiğinden ayrı ve o
# bağlama uygun bir not havuzu kullanılır — bu, rastgele üretilen verinin daha
# gerçekçi görünmesini sağlar.
_RASTGELE_MADDE_NOTLARI_BILISSEL = [
    "Soruyu tekrar okuma isteği oldu.",
    "Cevap vermeden önce uzun süre düşündü.",
    "İlk denemede doğru cevapladı, hızlı ve kararlı bir şekilde tamamladı.",
    "Dikkatinin dağıldığı gözlemlendi, tekrar yönlendirildi.",
    "Kalem tutuşunda ve çizim hızında yavaşlık gözlendi.",
    "Yönerge tekrarına ihtiyaç duydu.",
    "Bir kez silgi kullanarak düzeltme yaptı.",
    "Şekli/nesneyi bulmakta gecikme yaşadı.",
    "Yönergeye aykırı bir şekilde tamamladı, tekrar hatırlatıldı.",
    "Öğrencinin kendi yazısı/çizimidir.",
    "Bu görevde hiç zorlanmadı, hızlı bir performans gösterdi.",
    "Cevabını verdikten sonra kendi kendine kontrol etti.",
]

_RASTGELE_MADDE_NOTLARI_DUSUNME = [
    "Cevabı bulmadan önce sesli düşünerek ilerledi.",
    "İlk denemede doğru bağlantıyı/ilişkiyi kurdu.",
    "Kavramlar arası ilişkiyi kurmakta zorlandı, ek süre kullandı.",
    "Örnek üzerinden mantığı hızlıca kavradı.",
    "Sayısal işlemde küçük bir hata yaptı, kendi fark edip düzeltti.",
    "Günlük yaşam örneğiyle ilişkilendirerek mantıklı bir cevap üretti.",
    "Sıralama/kategorileme sırasında bir öğeyi yanlış gruba koydu.",
    "Soruyu tekrar okuma/dinleme isteği oldu.",
    "Hızlı ve kararlı bir şekilde cevapladı.",
    "Cevabını gerekçelendirirken tutarsız bir açıklama yaptı.",
    "Birden fazla olası cevabı değerlendirip en mantıklısını seçti.",
    "Yönerge tekrarına ihtiyaç duydu, sonrasında görevi tamamladı.",
]


def _rastgele_genel_bilgiler() -> dict:
    return {
        "ogrenci_ad": random.choice(_RASTGELE_OGRENCI_ADLARI),
        "ogrenci_sinif": str(random.randint(1, 8)),
        "ogrenci_yas": random.randint(7, 15),
        "uygulayan_ad": random.choice(_RASTGELE_UYGULAYAN_ADLARI),
        "uygulama_tarihi": date.today(),
        "uygulama_suresi": random.randint(30, 70),
        "basvuru_nedeni": random.choice(_RASTGELE_BASVURU_METINLERI),
        "uygulayici_gozlemi": random.choice(_RASTGELE_GOZLEM_METINLERI),
    }


with st.expander("🧪 Test Araçları (geliştirme amaçlı — gerçek değerlendirmede kullanmayın)"):
    st.caption(
        "Bu butonlar formu hızlıca doldurup uçtan uca akışı (rapor oluşturma dahil) "
        "test etmenizi sağlar. 'Örnek Doldur', gerçek bir uygulamadan (İsmail Bür - "
        "Barış Can Gür tarafından uygulanan B1 ve D1 Gözlem Formu, Puanlama "
        "Çizelgesi) alınan MADDE BAZLI puan ve gözlem yorumlarının TAMAMINI kullanır "
        "(hem Bilişsel Değerlendirme hem Düşünme Stratejileri). "
        "'Rastgele Doldur' tüm alanları rastgele değerlerle doldurur."
    )
    doldur_col1, doldur_col2 = st.columns(2)
    with doldur_col1:
        if st.button("📋 Örnek Doldur"):
            for k, v in _ORNEK_GENEL_BILGILER.items():
                st.session_state[k] = v
            _fill_battery_exact("bilissel", BILISSEL_TESTLER, _ORNEK_BILISSEL_MADDE_VERISI)
            _fill_battery_exact("dusunme", DUSUNME_TESTLER, _ORNEK_DUSUNME_MADDE_VERISI)
            st.rerun()
    with doldur_col2:
        if st.button("🎲 Rastgele Doldur"):
            for k, v in _rastgele_genel_bilgiler().items():
                st.session_state[k] = v
            _fill_battery_state(
                "bilissel", BILISSEL_TESTLER, randomize=True,
                not_havuzu=_RASTGELE_MADDE_NOTLARI_BILISSEL,
            )
            _fill_battery_state(
                "dusunme", DUSUNME_TESTLER, randomize=True,
                not_havuzu=_RASTGELE_MADDE_NOTLARI_DUSUNME,
            )
            st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# GENEL BİLGİLER
# ---------------------------------------------------------------------------
st.subheader("Genel Bilgiler")
gcol1, gcol2, gcol3 = st.columns(3)
with gcol1:
    st.text_input("Öğrencinin Adı/Soyadı", key="ogrenci_ad")
    st.text_input("Sınıfı", key="ogrenci_sinif")
with gcol2:
    st.number_input("Yaşı", min_value=0, max_value=25, step=1, key="ogrenci_yas")
    st.text_input("Uygulamayı Yapanın Adı/Soyadı", key="uygulayan_ad")
with gcol3:
    st.date_input("Uygulama Tarihi", key="uygulama_tarihi")
    st.number_input("Uygulama Süresi (dakika)", min_value=0, max_value=300, step=1, key="uygulama_suresi")
st.text_area("Başvuru Nedeni", key="basvuru_nedeni", height=68)
st.text_area(
    "Uygulayıcı Gözlemi (genel oturum gözlemi)",
    key="uygulayici_gozlemi",
    height=90,
    placeholder="Örn. Öğrencinin motivasyonu, dikkati, işbirliği, okuma/yazma desteği ihtiyacı vb. genel gözlemler...",
)

st.divider()

# ---------------------------------------------------------------------------
# SEKMELER: Bilişsel Değerlendirme / Düşünme Stratejileri
# ---------------------------------------------------------------------------
tab_bilissel, tab_dusunme = st.tabs(["🧩 Bilişsel Değerlendirme", "💡 Düşünme Stratejileri"])

with tab_bilissel:
    st.subheader("Bilişsel Değerlendirme Puanları ve Gözlemler")
    st.caption("10 alt test, her biri maksimum 10 puandır. Toplam bataryada en yüksek puan: 100.")
    bilissel_subtotals, bilissel_detay = render_battery("bilissel", BILISSEL_TESTLER)
    bilissel_toplam = sum(v[0] for v in bilissel_subtotals.values())
    st.metric("Bilişsel Değerlendirme Genel Toplamı", f"{bilissel_toplam:g} / 100")
    show_profile_chart(bilissel_subtotals, "Bilişsel Değerlendirme Profili (Alt Test Bazında)")

with tab_dusunme:
    st.subheader("Düşünme Stratejileri Puanları ve Gözlemler")
    st.caption("4 alt test, her biri maksimum 25 puandır. Toplam bataryada en yüksek puan: 100.")
    dusunme_subtotals, dusunme_detay = render_battery("dusunme", DUSUNME_TESTLER)
    dusunme_toplam = sum(v[0] for v in dusunme_subtotals.values())
    st.metric("Düşünme Stratejileri Genel Toplamı", f"{dusunme_toplam:g} / 100")
    show_profile_chart(dusunme_subtotals, "Düşünme Stratejileri Profili (Alt Test Bazında)")

st.divider()

# ---------------------------------------------------------------------------
# AI DESTEKLİ RAPOR OLUŞTURMA
# ---------------------------------------------------------------------------
st.subheader("Rapor Oluştur")

_TR_ASCII_MAP = str.maketrans(
    {
        "ş": "s", "Ş": "S", "ğ": "g", "Ğ": "G", "ı": "i", "İ": "I",
        "ö": "o", "Ö": "O", "ü": "u", "Ü": "U", "ç": "c", "Ç": "C",
    }
)


def _dosya_adi_parcasi(deger) -> str:
    """Dosya adı için güvenli bir metin parçası üretir (Türkçe karakterler ASCII'ye
    çevrilir, boşluklar '_' yapılır, dosya sisteminde sorun çıkarabilecek karakterler
    kaldırılır)."""
    metin = str(deger or "").translate(_TR_ASCII_MAP).strip()
    metin = re.sub(r"[^\w\-]+", "_", metin)
    return metin.strip("_") or "Bilinmiyor"


def build_report_filename(battery_kisa_adi: str, genel_bilgiler: dict) -> str:
    """<Batarya>_<OgrenciAdi>_<UygulayanAdi>_<Tarih>.pdf biçiminde dosya adı üretir."""
    uygulama_tarihi = genel_bilgiler.get("uygulama_tarihi")
    tarih_str = str(uygulama_tarihi) if uygulama_tarihi else date.today().isoformat()
    parcalar = [
        battery_kisa_adi,
        _dosya_adi_parcasi(genel_bilgiler.get("ogrenci_ad")),
        _dosya_adi_parcasi(genel_bilgiler.get("uygulayan_ad")),
        _dosya_adi_parcasi(tarih_str),
    ]
    return "_".join(parcalar) + ".pdf"

_secrets_key = None
try:
    _secrets_key = st.secrets.get("OPENAI_API_KEY")
except Exception:
    _secrets_key = None

with st.sidebar:
    st.header("AI Rapor Ayarları")
    if _secrets_key:
        st.success("OpenAI API anahtarı secrets üzerinden yüklendi.")
        api_key_input = _secrets_key
    else:
        api_key_input = st.text_input(
            "OpenAI API Anahtarı",
            type="password",
            key="openai_api_key_input",
            help="st.secrets içinde OPENAI_API_KEY tanımlarsanız bu alanı görmezsiniz.",
        )
        st.caption(
            "Anahtarınız yalnızca bu oturumda kullanılır, kaydedilmez. "
            "Kalıcı kullanım için .streamlit/secrets.toml içine OPENAI_API_KEY ekleyin."
        )

genel_bilgiler = {
    "ogrenci_ad": st.session_state.get("ogrenci_ad", ""),
    "ogrenci_sinif": st.session_state.get("ogrenci_sinif", ""),
    "ogrenci_yas": st.session_state.get("ogrenci_yas", 0),
    "uygulayan_ad": st.session_state.get("uygulayan_ad", ""),
    "uygulama_tarihi": st.session_state.get("uygulama_tarihi"),
    "uygulama_suresi": st.session_state.get("uygulama_suresi", 0),
    "basvuru_nedeni": st.session_state.get("basvuru_nedeni", ""),
    "uygulayici_gozlemi": st.session_state.get("uygulayici_gozlemi", ""),
}

rapor_col1, rapor_col2 = st.columns(2)
with rapor_col1:
    st.checkbox("Bilişsel Değerlendirme Raporu Oluştur", value=True, key="rapor_bilissel_secili")
with rapor_col2:
    st.checkbox("Düşünme Stratejileri Raporu Oluştur", value=True, key="rapor_dusunme_secili")

if "generated_pdfs" not in st.session_state:
    st.session_state["generated_pdfs"] = {}
if "taslaklar" not in st.session_state:
    # battery_key -> {"ai_content", "genel_bilgiler", "subtotals", "detayli_veri",
    #                  "battery_title", "profil_title", "dosya_on_eki"}
    # Taslak inceleme adımı (Süpervizyon Uzman Yanıtı önerisi): rapor doğrudan
    # PDF olarak indirilmeden önce, uygulayıcı AI'nin ürettiği yorumu/önerileri
    # gözden geçirebilir, isterse belirli alt testlere ek bir gözlem notu
    # ekleyebilir ve AI'nin kendi "öz-kontrol" bulgularını görebilir. Hiçbir
    # ek işlem yapmak istemeyen kullanıcı için ek not alanları TAMAMEN
    # OPSİYONELDİR; tek yapılması gereken "Taslağı Onayla ve PDF Oluştur"a
    # basmaktır.
    st.session_state["taslaklar"] = {}

_BATTERY_INFO = {
    "bilissel": {
        "checkbox_key": "rapor_bilissel_secili",
        "title": "Bilişsel Değerlendirme Gözlem Bataryası",
        "profil_title": "Bilişsel Değerlendirme Profili",
        "dosya_on_eki": "Bilissel_Degerlendirme_Raporu",
        "subtotals": bilissel_subtotals,
        "detayli_veri": bilissel_detay,
        "kisa_ad": "Bilişsel Değerlendirme",
    },
    "dusunme": {
        "checkbox_key": "rapor_dusunme_secili",
        "title": "Düşünme Stratejileri Gözlem Bataryası",
        "profil_title": "Düşünme Stratejileri Profili",
        "dosya_on_eki": "Dusunme_Stratejileri_Raporu",
        "subtotals": dusunme_subtotals,
        "detayli_veri": dusunme_detay,
        "kisa_ad": "Düşünme Stratejileri",
    },
}

if st.button("📝 Taslak Oluştur", type="primary"):
    if not genel_bilgiler["ogrenci_ad"].strip():
        st.warning("Lütfen önce öğrencinin adı/soyadını girin.")
    elif not api_key_input:
        st.warning("Lütfen kenar çubuğundan OpenAI API anahtarınızı girin (veya secrets içine ekleyin).")
    else:
        from report_generator import generate_report_content

        for battery_key, info in _BATTERY_INFO.items():
            if not st.session_state.get(info["checkbox_key"]):
                continue
            with st.spinner(f"{info['kisa_ad']} taslağı AI tarafından hazırlanıyor..."):
                try:
                    ai_content = generate_report_content(
                        battery_key=battery_key,
                        genel_bilgiler=genel_bilgiler,
                        subtotals=info["subtotals"],
                        detayli_veri=info["detayli_veri"],
                        api_key=api_key_input,
                    )
                    st.session_state["taslaklar"][battery_key] = {
                        "ai_content": ai_content,
                        "genel_bilgiler": dict(genel_bilgiler),
                        "subtotals": info["subtotals"],
                        "detayli_veri": info["detayli_veri"],
                        "battery_title": info["title"],
                        "profil_title": info["profil_title"],
                        "dosya_on_eki": info["dosya_on_eki"],
                    }
                    st.success(f"{info['kisa_ad']} taslağı hazır — aşağıda inceleyip onaylayabilirsiniz.")
                except Exception as exc:
                    st.error(f"{info['kisa_ad']} taslağı oluşturulamadı: {exc}")

if st.session_state["taslaklar"]:
    st.divider()
    st.subheader("Taslak İnceleme")
    st.caption(
        "Rapor PDF'e dönüştürülmeden önce burada gözden geçirilebilir. Aşağıdaki "
        "'Uygulayıcı notu' önerileri ve 'AI Öz-Kontrol' bulguları SADECE bu ekranda "
        "gösterilir; PDF'e eklenmez. Ek bir şey eklemek istemiyorsanız hiçbir alanı "
        "doldurmadan doğrudan 'Taslağı Onayla ve PDF Oluştur' butonuna geçebilirsiniz."
    )

    for battery_key, taslak in list(st.session_state["taslaklar"].items()):
        ai_content = taslak["ai_content"]
        with st.expander(f"📄 {taslak['battery_title']} — Taslak", expanded=True):
            self_check = ai_content.get("self_check_notlari") or []
            if self_check:
                with st.expander("🔎 AI Öz-Kontrol Notları (süpervizyon için — PDF'e eklenmez)"):
                    for bulgu in self_check:
                        st.warning(bulgu)

            for test_adi, sonuc in ai_content.get("alt_testler", {}).items():
                st.markdown(f"**{test_adi}**")
                st.write(sonuc.get("yorum", ""))
                if sonuc.get("oneri"):
                    st.markdown(f"*Öneri:* {sonuc['oneri']}")
                editor_notu = (sonuc.get("editor_notu") or "").strip()
                if editor_notu:
                    st.info(editor_notu)
                st.text_area(
                    "Ek gözleminiz (opsiyonel — emin değilseniz boş bırakabilirsiniz)",
                    key=f"ek_not_{battery_key}_{test_adi}",
                    height=60,
                    placeholder="PDF oluşturulmadan önce bu alt test için eklemek istediğiniz bir gözlem varsa buraya yazın.",
                )
                st.divider()

            st.markdown("**Sonuç ve Öneriler (taslak):**")
            st.write(ai_content.get("sonuc_ve_oneriler", ""))
            st.caption(
                "Not: Ek gözlem eklediğiniz alt test(ler) onay sırasında yeniden "
                "üretilir; bu durumda 'Sonuç ve Öneriler' bölümü de güncel yorumlara "
                "göre otomatik olarak yeniden sentezlenir."
            )

            finalize_col1, finalize_col2 = st.columns([1, 1])
            with finalize_col1:
                onayla_tiklandi = st.button(
                    "✅ Taslağı Onayla ve PDF Oluştur", key=f"finalize_{battery_key}", type="primary"
                )
            with finalize_col2:
                sil_tiklandi = st.button("🗑️ Taslağı Sil ve Yeniden Oluştur", key=f"discard_{battery_key}")

            if onayla_tiklandi:
                from report_generator import finalize_draft_report
                from pdf_builder import build_pdf, render_profile_chart

                ek_notlar = {
                    test_adi: st.session_state.get(f"ek_not_{battery_key}_{test_adi}", "")
                    for test_adi in ai_content.get("alt_testler", {})
                }
                with st.spinner("Taslak sonlandırılıyor ve PDF oluşturuluyor..."):
                    try:
                        nihai_ai_content = finalize_draft_report(
                            battery_key=battery_key,
                            genel_bilgiler=taslak["genel_bilgiler"],
                            subtotals=taslak["subtotals"],
                            detayli_veri=taslak["detayli_veri"],
                            ai_content=ai_content,
                            ek_notlar=ek_notlar,
                            api_key=api_key_input,
                        )
                        chart_png = render_profile_chart(taslak["subtotals"], taslak["profil_title"])
                        pdf_bytes = build_pdf(
                            battery_key=battery_key,
                            battery_title=taslak["battery_title"],
                            genel_bilgiler=taslak["genel_bilgiler"],
                            subtotals=taslak["subtotals"],
                            ai_content=nihai_ai_content,
                            chart_png=chart_png,
                        )
                        dosya_adi = build_report_filename(taslak["dosya_on_eki"], taslak["genel_bilgiler"])
                        st.session_state["generated_pdfs"][dosya_adi] = pdf_bytes
                        del st.session_state["taslaklar"][battery_key]
                        st.success(f"{taslak['battery_title']} raporu hazır, aşağıdan indirebilirsiniz.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Rapor sonlandırılamadı: {exc}")

            if sil_tiklandi:
                del st.session_state["taslaklar"][battery_key]
                st.rerun()

if st.session_state["generated_pdfs"]:
    st.divider()
    st.markdown("**Hazır Raporlar:**")
    for dosya_adi, pdf_bytes in st.session_state["generated_pdfs"].items():
        st.download_button(
            f"⬇️ {dosya_adi} indir",
            data=pdf_bytes,
            file_name=dosya_adi,
            mime="application/pdf",
            key=f"download_{dosya_adi}",
        )
