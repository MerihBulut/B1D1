"""B1D1 AI Rapor Motoru.

Bu modül, app.py'de toplanan puan + gözlem verilerini; Kılavuz'dan alınan sabit
alt test açıklamaları, puanlama eşikleri ve onaylı rapor örneklerinden alınan
üslup referanslarıyla birlikte OpenAI'a gönderir ve yapısal JSON çıktı alır.

Mimari not: Tek bir API çağrısında 10 alt testi + sonuç bölümünü aynı anda
istemek, modelin dikkatini görevler arasında bölmesine ve uzunluk/derinlik
talimatlarına tam uymamasına yol açıyordu. Bunun için her alt test AYRI ve
ODAKLANMIŞ bir API çağrısıyla (paralel olarak) üretilir; sonuç bölümü de,
tüm alt test yorumları tamamlandıktan sonra ayrı bir çağrıyla, önceki
yorumlara referansla sentezlenir.

Bilimsel doğruluk ilkesi: AI, alt testlerin "ne ölçtüğü" bilgisini icat etmez;
bu bilgi burada sabit metin olarak tanımlıdır. AI sadece girilen puan + madde
bazlı gözlem notlarını bu sabit çerçeveye oturtarak yorumlar.

Süpervizyon revizyonu (Ağustos 2026): B1+D1 Süpervizyon Ders Kitabı ve uzman
geri bildirimi doğrultusunda, önceki sürümde bazı alanlar (çapraz referans,
öneri) HER alt test için ZORUNLU tutuluyor ve gözlem notu yokken puan
düzeyinden "makul bir çıkarım" üretilmesi isteniyordu. Bu, kanıtsız mekanizma
icadına ve yapay "tutarlılık" iddialarına yol açabiliyordu. Bu sürümde:
  - Gözlem notu yoksa AI görev talebini açıklar ama öğrenciye özgü mekanizma
    iddia ETMEZ.
  - Çapraz referans ve öneri alanları OPSİYONELDİR; yalnızca gerçek kanıt
    varsa doldurulur.
  - Kısa/tek kelimelik uzman notları ("hızlı", "tekrar", "silgi" vb.) GEÇERLİ
    ham veri sayılır ve anlamı değiştirilmeden genişletilir.
  - Nedensellik dili kanıt gücüne göre kademelendirilir.
  - Rapor tamamlandıktan sonra, süpervizörün fark edebileceği şüpheli
    noktaları (kanıtsız iddia, anlam kayması, sahte tutarlılık vb.) işaretleyen
    bir "öz-kontrol" geçişi çalıştırılır (raporu OTOMATİK DEĞİŞTİRMEZ, sadece
    ekranda uygulayıcıya/süpervizöre gösterilir).
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

try:
    from openai import RateLimitError
except ImportError:  # openai paketi henüz kurulu değilse çağrı zamanında hata verilecek
    RateLimitError = None  # type: ignore[assignment,misc]

# OpenAI hesabındaki TPM (dakikada token) limiti düşük olabileceğinden (bkz.
# rate_limit_exceeded hatası), alt test çağrılarını AYNI ANDA fazla sayıda
# göndermiyoruz; bunun yerine sınırlı eşzamanlılık + akıllı yeniden deneme
# (429 hata mesajındaki "try again in Xs" süresini bekleyerek) kullanıyoruz.
_MAX_PARALEL_CAGRI = 2
_RETRY_WAIT_REGEX = re.compile(r"try again in ([\d.]+)s", re.IGNORECASE)


# ---------------------------------------------------------------------------
# SABİT ALT TEST AÇIKLAMALARI (Kılavuz'dan alınmıştır, AI tarafından üretilmez)
# ---------------------------------------------------------------------------
BILISSEL_TEST_ACIKLAMALARI: dict[str, str] = {
    "Alt Test 1 - El-Göz Koordinasyonu (EGK)": (
        "Bu alt test, grafik motor sıralama yeteneğini ve hareketin kalitesini "
        "(yazma için çok önemli olan akıcılığı, kontrolü ve sürekliliği) "
        "değerlendirir. Bu alandaki güçlük; özellikle ödev yapma, detayları fark "
        "etme, yazma becerileri, satır takibi, kaba motor beceriler, uzamsal algı, "
        "denge, zamanlama ve sıralı talimatları takip becerilerinde olası "
        "performans kayıplarına yol açabilir."
    ),
    "Alt Test 2 - Şekil-Zemin Algısı (ŞZ)": (
        "Bu alt test, çocuğun net algıya yol açan dikkat süreçlerini seçme, "
        "kontrol etme ve yöneltme yeteneğini ölçer; seçici dikkat sürecine "
        "odaklanır. Dikkat alanını oluşturan alt becerilerden seçici dikkat "
        "becerileri; harf tanıma, ayırt edicilik ve görsel bilgiyi işleme "
        "süreçlerini doğrudan etkiler."
    ),
    "Alt Test 3 - Şekil Değişmezliği (ŞD)": (
        "Bu alt test, çocuğun şekiller, grafikler, harflerle ilgili önemli "
        "algısal detayları koruyup korumadığını test etmektir; boyut, yön ve "
        "konumundaki belirgin değişikliklere rağmen sembolleri, figürleri, "
        "şekilleri tanımlama yeteneğidir. Görsel izlenimin üç boyutlu bir "
        "seviyeden iki boyutlu bir seviyeye aktarılmasını içerir. Okuma veya "
        "yazma faaliyeti için çok önemlidir."
    ),
    "Alt Test 4 - Mekansal Konum (MK)": (
        "Bu alt test, çocuk ile nesne arasındaki ilişkiyi yani nesnenin "
        "gözlemciye göre yukarıda, aşağıda, arkasında, önünde, yanında vb. olma "
        "durumunu algılama yeteneğini ölçer. Bu, çocuğun uzayda düzeni organize "
        "etme ve görme yeteneğinden kaynaklanır; bu beceri doğası gereği "
        "ilerleyicidir ve somut algısal temel, daha sonra soyut düzeyde işlemler "
        "için temel oluşturur."
    ),
    "Alt Test 5 - Uzamsal İlişkiler (Uİ)": (
        "Bu alt test, uzaydaki konumun bir uzantısıdır. İki veya daha fazla "
        "nesne arasındaki ilişkiyi, kendimizle ve birbirleriyle ilişkili olarak "
        "görme yeteneğini test eder. Bu alan, Mekânsal Konum alt testiyle "
        "kavramsal olarak yakından ilişkilidir ve iki test arasındaki puan "
        "tutarlılığı değerlendirmede önemli bir gösterge olarak kullanılır."
    ),
    "Alt Test 6 - İşitsel Algı (İA)": (
        "Bu alt test işitsel uyaranlara anlam verme yeteneğini, sözel olmayan "
        "bilgiyi işitsel olarak algılamayı, işitsel sıralamayı, işitsel ayrımı, "
        "fonem analizini, fonemik ilişkilendirme ve dolaylı olarak sözel "
        "akıcılığını ölçer. Bu süreçler herhangi bir dili öğrenme, okuma, "
        "heceleme ve yazma için önkoşul olan kodlama yeteneği ile kelime "
        "dağarcığını da doğrudan etkiler."
    ),
    "Alt Test 7 - Bilişsel Beceriler (BY)": (
        "Bu test çocukların uyaranları ters sırada manipüle etme yeteneğini, "
        "görünüşte farklı uyaranlardaki benzer nitelikleri soyutlamasını, ortak "
        "kategorideki ince farkı ayırt etme yeteneğini ve kategorize etme "
        "yeteneğini test eder. Dolaylı olarak, çocuğun deneyimlerinden gelen "
        "girdinin kodlanması ve hafızaya alınmasını içeren bilişsel işleme "
        "seviyesini ve daha yüksek düzeyde düşünme süreçlerini ölçer; soyutlama, "
        "kategorize etme ve genelleme yeteneklerini eşzamanlı değerlendirir."
    ),
    "Alt Test 8 - Hafıza (B)": (
        "Bu alt test, neredeyse tüm öğrenme süreçleri için gereken bir "
        "kolaylaştırıcı olan belleği test eder. Bellek zayıflıkları; işlemleme "
        "hızı, işleyen bellek, birim bilgi tutma kapasitesi ve Kavram "
        "Formasyonu, Akıl Yürütme, Problem Çözme gibi belleğe dayalı diğer "
        "bilişsel süreçlerde de performans kaybına yol açabilir."
    ),
    "Alt Test 9 - Alıcı Dil (AD)": (
        "Bu alt test sözel-görsel uyaranların kodlama süreçlerini, yani anlamayı "
        "sağlamak için spontane semantik işlemlemeyi, yeni kelimeler üretmesi "
        "beklenerek sözel akıcılığını, uzun süreli hafıza seviyesi ve "
        "hatırlamayla ilgili sözel akıcılığını test etmeyi amaçlar. Ayrıca "
        "çocuğun gözlem yeteneği, maruz kalma, kelime bilgisi ve tesadüfi "
        "öğrenme potansiyeli hakkında da bilgi verir."
    ),
    "Alt Test 10 - İfade Edici Dil (İED)": (
        "Bu alt test çocuğun sözdizimsel-semantik hakimiyetini, ifade "
        "becerisindeki düzeyini ve dil bilimsel yapılar hakkındaki farkındalığını "
        "test etmeyi amaçlar. Uyaranın çocuk tarafından algılanması, uyaranı "
        "temsil etmek için sözcük dağarcığında doğru kelimeleri bulma ve "
        "kelimeleri doğru bir şekilde oluşturulmuş cümlelerde kullanma becerisi "
        "ölçülür."
    ),
}

DUSUNME_TEST_ACIKLAMALARI: dict[str, str] = {
    "Alt Test 1 - Bellek": (
        "Bu alt test, çocuğun farklı bilgi türlerini nasıl işlediğini, işlemleme "
        "hızını, stratejik düşünmeyi, bilgiyi saklama ve gerektiğinde geri "
        "çağırma, bilgiyi tekrar etme, kodlama ve parçalama yoluyla eski "
        "bilgilere entegre etme gibi becerileri kapsayan Asosiyatif Bellek "
        "performansını 5 alt madde ile ölçer. Asosiyatif bellek, iki veya daha "
        "fazla bilgi arasında bağlantı kurma ve bu bağlantıları depolama "
        "yeteneğidir. Bellek performansındaki zayıflıklar; bilgiyi bellekte "
        "tutmayı ve geri çağırmayı gerektiren Kavram Formasyonu, Akıl Yürütme "
        "ve Problem Çözme alt testlerindeki performansı da olumsuz "
        "etkileyebilir."
    ),
    "Alt Test 2 - Kavram Formasyonu": (
        "Bu alt test, çocuğun kavram gelişim düzeyini test eder; test "
        "maddeleri aracılığıyla soyutlama, kategorize etme ve genelleme "
        "yeteneği ölçülür. Bu beceri; sınıflandırma, genelleme ve kavramsal "
        "düzeyde düşünme için temel oluşturur ve Asosiyatif Bellek ile Alıcı "
        "Dil becerilerindeki performans kayıpları bu alanı da olumsuz "
        "etkileyebilir."
    ),
    "Alt Test 3 - Akıl Yürütme": (
        "Bu alt test, çocuğun öğrenme sırasında gerçekleşen bilişsel süreçler "
        "olan tümevarım, tümdengelim, muhakeme etme ve tahmin etme "
        "becerilerini test eder. Akıl yürütme zayıflıkları, matematiksel "
        "problem çözme ve günlük yaşam mantık yürütme durumlarında "
        "güçlüklere yol açabilir; bu beceri Kavram Formasyonu alt testindeki "
        "soyutlama/kategorize etme becerileriyle yakından ilişkilidir."
    ),
    "Alt Test 4 - Problem Çözme": (
        "Bu alt test, çocuğun sosyal, matematiksel ve şekilsel problemleri "
        "içeren günlük yaşam durumlarına ilişkin pratik problemlere mantıklı, "
        "uygulanabilir çözümler üretme becerisini ölçer. Bu beceri; bellek, "
        "akıl yürütme ve kavram formasyonu becerilerinin bütüncül biçimde "
        "kullanılmasını gerektirir, bu nedenle bu üç alanda gözlenen "
        "zayıflıklar problem çözme performansına da yansıyabilir."
    ),
}


# ---------------------------------------------------------------------------
# PUANLAMA EŞİKLERİ (Kılavuz'dan birebir aktarılmıştır)
# ---------------------------------------------------------------------------
PUANLAMA_ESIKLERI_PROMPT = """
Puanlama eşikleri ve yorumlama çerçevesi (Kılavuz'dan birebir alınmıştır, bu eşiklere KESİNLİKLE uy):

Bilişsel Değerlendirme Gözlem Bataryası (her alt test 10 üzerinden):
- 3 ve altı puan: Ciddi düzeyde performans kaybı / zayıflık.
- 4 puan: Orta düzeyde performans kaybı.
- 5 puan: Hafif düzeyde performans kaybı.
- 6-7 puan: Sınırda performans; ilişkili diğer alt testlerin puanlarıyla birlikte değerlendirilmeli (tutarlılık kontrolü yapılmalı).
- 8-10 puan: Güçlü/yeterli performans.
- Toplam bataryada 30 puan ve altı: Ciddi düzeyde öğrenme güçlüğü riski göstergesi olarak değerlendirilir.

Düşünme Stratejileri Gözlem Bataryası (her alt test 25 üzerinden, aynı oransal mantıkla):
- Alt testin %30'u ve altı (yaklaşık 7,5 puan ve altı): Ciddi düzeyde performans kaybı.
- Alt testin %40'ı civarı (yaklaşık 10 puan): Orta düzeyde performans kaybı.
- Alt testin %50'si civarı (yaklaşık 12,5 puan): Hafif düzeyde performans kaybı.
- Alt testin %60-70'i (yaklaşık 15-17,5 puan): Sınırda performans; ilişkili alt testlerle birlikte değerlendirilmeli.
- Alt testin %80'i ve üstü (20 puan ve üstü): Güçlü/yeterli performans.

Kavramsal olarak ilişkili alt test çiftleri (bunlar sadece HANGİ çiftlerin arka
planda araştırılacağını gösterir; puanları yakınsa bile GERÇEK davranışsal/
stratejik örtüşme kanıtı yoksa raporda "tutarlı" denemez — bkz. ÇAPRAZ REFERANS
KURALI):
- Mekansal Konum (MK) <-> Uzamsal İlişkiler (Uİ)
- Bellek <-> Kavram Formasyonu, Akıl Yürütme, Problem Çözme
""".strip()


# ---------------------------------------------------------------------------
# TELAFİ EDİCİ EĞİTİM ÖNERİLERİ İÇİN ESİN KAYNAĞI (zorunlu sabit liste DEĞİL;
# AI'ın somut, isimli öneriler üretmesi için kelime/örnek havuzu olarak verilir)
# ---------------------------------------------------------------------------
TELAFI_EDICI_ONERI_HAVUZU = """
Somut telafi edici eğitim programı/etkinlik/oyun örnekleri (esin kaynağı olarak kullan,
öğrencinin puan ve gözlem profiline uygun olanları seç, zorunlu bir liste değildir,
gerekirse benzer nitelikte başka örnekler de üretebilirsin):
- Görsel-motor/el-göz koordinasyonu: çizgi çalışmaları, boyama, kesme-yapıştırma, labirent
  çalışmaları, sınırlı alanda yazıyı planlama çalışmaları.
- Görsel dikkat/şekil-zemin: bulmaca, "Bak bakalım ne değişti?", "Look Look", takistoskop
  çalışmaları, göz kasları ve görme genişliği egzersizleri.
- Mekânsal/uzamsal beceriler: lego, maket, yapboz, harita okuma, yön bulma oyunları, modele
  bakarak çalışma, "Pylos", "Dizios".
- İşitsel algı/işitsel kısa süreli bellek: ritim çalışmaları, sesli hikaye dinleme, tekerleme-şiir
  ezberleme, önceden hazırlanmış sorularla duyduğu bilgiyi hatırlama çalışmaları, "Panic Lab",
  "Tik Tak Bom", "Bak Şu Dinleyene".
- Kavram formasyonu/sınıflama/kategorize etme: "Dedektif", "Qwirkle", "Red Storm", "Hayalet",
  ortak özellik belirleme ve sınıflama çalışmaları.
- Bellek/hızlı isimlendirme: hafıza kartları, zihinden bilgi çağırma ve hızlı isimlendirme
  egzersizleri (görsel kartlarla), kelime oyunları.
- Dil (alıcı/ifade edici): okuma-anlama etkinlikleri, hikaye yazma, sözel anlatım çalışmaları,
  cümle dizilimi/olay sıralaması/ana fikir belirleme çalışmaları, "Türkçe PREP" okuma ve
  bilişsel becerileri güçlendirme programı.
- Akıl yürütme/problem çözme/strateji: satranç, strateji kutu oyunları, günlük yaşam problem
  senaryolarıyla çalışma.
""".strip()


# ---------------------------------------------------------------------------
# BU ALT TESTE ÖZGÜ İFADE REHBERİ (B1D1 Süpervizyon Ders Kitabı'ndan, s.4-15)
# Her B1 alt testi için "kaçınılması gereken" (tanı/etiket gibi kesin ifade) ve
# "tercih edilen" (süreç odaklı, ihtiyatlı ifade) örnek CÜMLE ÇİFTİ. Bunlar
# HAZIR/KOŞULSUZ bir cümle bankası DEĞİLDİR — sadece o alt test için ilgili
# kanıt varsa kullanılabilecek bir ÜSLUP referansıdır; her çağrıya sadece o
# çağrının konusu olan TEK alt testin çifti eklenir (token maliyetini
# artırmamak için tüm liste her seferinde gönderilmez).
# ---------------------------------------------------------------------------
BILISSEL_ORNEK_IFADELER: dict[str, dict[str, str]] = {
    "Alt Test 1 - El-Göz Koordinasyonu (EGK)": {
        "kacin": "İnce motor becerisi zayıftır.",
        "tercih": (
            "Çizgi sınırlarını koruma ve hareket yönünü sürdürme gerektiren "
            "görevlerde zorlanma gözlenmiştir; görsel izleme, mekânsal "
            "yönelim ve planlamanın katkısı birlikte değerlendirilmelidir."
        ),
    },
    "Alt Test 2 - Şekil-Zemin Algısı (ŞZ)": {
        "kacin": "Görsel dikkati zayıftır.",
        "tercih": (
            "Karmaşık görsel alan içinde hedef uyaranı seçme ve sistematik "
            "taramayı sürdürme sırasında zorlanma gözlenmiştir."
        ),
    },
    "Alt Test 3 - Şekil Değişmezliği (ŞD)": {
        "kacin": "Şekil sabitliği bozuktur.",
        "tercih": (
            "Görsel biçimin farklı yön, konum veya sunumlarda değişmeden "
            "tanınmasını gerektiren görevlerde zorlanma görülmüştür."
        ),
    },
    "Alt Test 4 - Mekansal Konum (MK)": {
        "kacin": "Mekânsal konumu bilmiyor.",
        "tercih": (
            "Sözel konum kavramlarını görsel düzenle eşleme sırasında "
            "zorlanmıştır; alıcı dil etkisi ayrıca değerlendirilmelidir."
        ),
    },
    "Alt Test 5 - Uzamsal İlişkiler (Uİ)": {
        "kacin": "Uzamsal algısı zayıftır.",
        "tercih": (
            "Birden fazla görsel unsur arasındaki konumu bütünleştirme ve "
            "düzeni yeniden oluşturma sırasında zorlanma gözlenmiştir."
        ),
    },
    "Alt Test 6 - İşitsel Algı (İA)": {
        "kacin": "Sesleri ayırt edemiyor.",
        "tercih": (
            "Uyaran sayısı arttığında belirginleşen zorlanma sıralama belleği "
            "ve işitsel dikkat katkısını düşündürmektedir."
        ),
    },
    "Alt Test 7 - Bilişsel Beceriler (BY)": {
        "kacin": "Bilişsel kapasitesi düşüktür.",
        "tercih": (
            "Dil ve çalışma belleği talepleri nedeniyle sonuç genel bilişsel "
            "kapasite olarak yorumlanmamalıdır."
        ),
    },
    "Alt Test 8 - Hafıza (B)": {
        "kacin": "Hafızası zayıftır.",
        "tercih": (
            "Uyaran sayısı ve işlem basamağı arttıkça bilginin korunması ve "
            "doğru sırada geri çağrılmasının güçleştiği görülmüştür."
        ),
    },
    "Alt Test 9 - Alıcı Dil (AD)": {
        "kacin": "Yönergeleri anlamıyor.",
        "tercih": (
            "Sözel yönergelerin uzunluğu ve dilbilgisel karmaşıklığı "
            "arttığında performansın düştüğü görülmüştür."
        ),
    },
    "Alt Test 10 - İfade Edici Dil (İED)": {
        "kacin": "Kavram bilgisi yetersizdir.",
        "tercih": (
            "Temel kavramı bildiği ancak uygun sözcüğü bulma ve "
            "düşüncelerini düzenli cümleler hâlinde aktarma sırasında "
            "zorlandığı gözlenmiştir."
        ),
    },
}


# ---------------------------------------------------------------------------
# ÜSLUP/TON REFERANSI İÇİN FEW-SHOT ÖRNEKLER
# (Onaylı raporlardan alınmış, isimler anonimleştirilmiş kısa alıntılardır.
#  Bunlar AI'a SADECE dil/ton/yapı referansı olarak verilir; öğrenciye özgü
#  hiçbir bilgi (isim, tarih) içermez ve doğrudan kopyalanmamalıdır.)
# ---------------------------------------------------------------------------
SUBTEST_FEW_SHOT_EXAMPLE = """
Örnek (TAM UZUNLUKTA bir alt test yorumu — üslup/ton/yapı/DETAY SEVİYESİ referansıdır,
KOPYALAMA, konusu farklı olabilir; bu örnekte hem madde notu VARDIR hem de çapraz
referans için gerçek bir davranışsal örtüşme kanıtı vardır — kendi öğrencinde
böyle bir kanıt yoksa ilgili alanı boş bırakman GEREKİR):

paragraf_1_puan_degerlendirmesi: "Öğrencinin Şekil-Zemin Algısı alt testinden elde
ettiği puan 4/10'dur. Öğrencinin elde ettiği puanın; özellikle seçici dikkat, harf
tanıma, ayırt edicilik ve görsel bilgiyi işleme ile ilgili akademik beceriler
üzerindeki öğrenme deneyimlerine olumsuz yansıyabilecek düzeyde olduğu
değerlendirilmiştir. Bu alandaki güçlüğün özellikle satır takibi, kelime ayırt etme
ve karmaşık görsel materyalde hedef bilgiyi bulma becerilerinde performans
kayıplarına yol açabileceği düşünülmektedir."

paragraf_2_somut_gozlem: "Uygulama sırasında öğrencinin ilgili şekli bulmakta
gecikme yaşadığı ve 3. soruda hedef nesne dışında iki fazladan şekli işaretlediği
gözlenmiştir; bu durum, uygulayıcı gözleminde belirtilen 'dikkatin kolay dağılması'
notuyla örtüşmektedir."

paragraf_3_capraz_referans: "Öğrencinin bu alt testten aldığı puan ve gözlemler
doğrultusunda, değerlendirilen diğer alt testlerden Şekil Değişmezliği alt testinde
de görsel ayrıntıları fark etmede benzer bir güçlük sergilediği (her iki testte de
hedefi kalabalık/çeldirici görsel alandan ayırt etmede gecikme davranışı
tekrarlanmıştır); bu nedenle iki alt test arasında davranışsal olarak desteklenen
bir tutarlılık gözlenmiştir."

oneri: "Bu sebepten telafi edici eğitim programında görsel dikkat ve ayırt etme
becerilerini güçlendirmek amacıyla bulmaca çalışmaları, 'Bak bakalım ne değişti?'
tarzı dikkat oyunları ve takistoskop çalışmalarına yer verilmesi, öğrencinin öğrenme
performansı üzerinde olumlu katkı sağlayacaktır."

editor_notu_onerisi: "" (bu örnekte veri zaten yeterince zengin olduğu için boş
bırakılmıştır — sadece GERÇEKTEN faydalı olacaksa doldur.)
""".strip()

CONCLUSION_FEW_SHOT_EXAMPLE = """
Örnek (sonuç bölümü — kategorizasyon + somut öneri + gerekirse yönlendirme,
BU KADAR UZUN ve DETAYLI bir sonuç bölümü bekleniyor, KOPYALAMA):

"Uygulanan bataryada öğrencinin elde ettiği toplam puan 68/100'dür. Şekil
Değişmezliği ve Bilişsel Beceriler alanları öğrencinin güçlü performans
sergilediği alanlardır; bu alanlardaki potansiyelin ileri düzey etkinliklerle
desteklenmesi önerilir. Mekansal Konum ve Uzamsal İlişkiler alt testlerinde
sınırda performans gözlenmiş olup, bu iki alt test arasında tutarlılık
saptanmıştır; bu durum yön becerileri ve görsel kopyalama alanındaki güçlüğün
tutarlı bir örüntü oluşturduğunu göstermektedir. El-Göz Koordinasyonu alanında
hafif düzeyde performans kaybı gözlenmiş olup, bu durumun yazma akıcılığı ve
satır takibi üzerinde olumsuz etki yaratabileceği değerlendirilmiştir. Tüm bu
tespitler doğrultusunda öncelikli olarak yön ve uzamsal beceriler alanına
yönelik modele bakarak çalışma, lego/yapboz ile uzamsal kurgu ve harita okuma
etkinliklerine yer verilmesi; ek olarak El-Göz Koordinasyonu için çizgi
kalitesini artırıcı çalışmalar yapılması önerilmektedir. Ailenin sürece dahil
edilmesi ve evde de bu etkinliklerin düzenli olarak desteklenmesi, ilerlemeyi
hızlandıracaktır. Değerlendirme sürecinde öğrencinin görevden kolayca vazgeçme
eğilimi ve sık sık 'yapamıyorum' ifadesini kullanması dikkat çekmiştir; bu durum
öğrenilmiş çaresizlik belirtisi olarak değerlendirilebileceğinden, öğrencinin bir
psikolog tarafından değerlendirilmesinin uygun olacağı düşünülmektedir."
""".strip()


# ---------------------------------------------------------------------------
# KISA UZMAN NOTU GENİŞLETME TABLOSU (uzmanın B1D1 Bulgular Raporuna Yanıtı'ndan
# birebir alınmıştır). Uygulayıcılar sahada çoğu zaman uzun cümleler değil,
# tek kelimelik/kısa notlar alır (örn. "hızlı", "tekrar", "silgi"). Bu tablo,
# AI'nin bu kısa notları ANLAMINI DEĞİŞTİRMEDEN profesyonel dile genişletmesi
# için doğrudan referanstır; bu notlar GEÇERSİZ veya "yetersiz" veri DEĞİLDİR.
# ---------------------------------------------------------------------------
KISA_NOT_GENISLETME_TABLOSU = """
KISA UZMAN NOTU GENİŞLETME KURALI: Bir madde notu tek kelime veya kısa bir
ifade olsa bile (örn. "hızlı", "tekrar", "silgi") GEÇERLİ HAM VERİDİR; bunu
görmezden gelme veya yetersiz sayma. Notu SADECE profesyonel dile genişlet,
anlamını DEĞİŞTİRME veya nottan ÇIKARILAMAYACAK bir mekanizma/özellik EKLEME.
Örnekler (bu mantığı uygula, örnekleri birebir kopyalama):
- "hızlı" -> GÜVENLİ: "Görevi hızlı tamamladığı gözlenmiştir." YASAK: "Dürtüseldir / dikkatsizdir."
- "çok düşündü" -> GÜVENLİ: "Yanıt öncesinde uzun süre düşündüğü gözlenmiştir." YASAK: "İşlemleme hızı düşüktür."
- "tekrar" -> GÜVENLİ: "Yönerge/uyaran tekrarına ihtiyaç duyduğu kaydedilmiştir." YASAK: "Anlamadı / belleği zayıftır."
- "silgi" -> GÜVENLİ: "Yanıtında silgi kullanarak değişiklik yaptığı gözlenmiştir." YASAK: "Hatasını bağımsız fark etti / dikkati dağıldı."
- "kendisi düzeltti" -> GÜVENLİ: "Yanlış yanıtını bağımsız fark ederek düzelttiği gözlenmiştir." YASAK: "Genel öz-düzenleme becerisi güçlüdür." (tek maddeden genel bir beceriye SIÇRAMA YAPMA)
- "10 dk" -> GÜVENLİ: "Görevin tamamlanması yaklaşık 10 dakika sürmüştür." YASAK: "Yavaş işlemleme vardır." (karşılaştırma ölçütü olmadan süre tek başına yorumlanamaz)
- "b-d" -> GÜVENLİ: "b-d harfleri arasında karıştırma gözlenmiştir." YASAK: "Disleksi vardır." (tanısal dil KESİNLİKLE YASAK)
""".strip()


NEDENSELLIK_KADEME_PROMPT = """
NEDENSELLİK DİLİ KANIT GÜCÜNE GÖRE KADEMELENDİRİLİR: Temkinli/olası bir kelime
kullanmak, kanıtsız bir mekanizmayı MEŞRULAŞTIRMAZ. Önce kanıtın var olup
olmadığına karar ver, SONRA aşağıdaki kademeye göre kesinlik seviyesini seç:
- KANIT YOK (sadece tek bir puan, hiç ilgili gözlem notu yok): Nedensellik/
  mekanizma iddiası KURMA; sadece puanı ve görevin GENEL OLARAK neyi
  gerektirdiğini anlat.
- ZAYIF/DOLAYLI KANIT (tek bir kısa madde notu var): "ilişkili olabilir" kullan.
- ORTA DÜZEY KANIT (puan + tutarlı görev talebi örtüşmesi var): "katkıda
  bulunmuş olabilir" kullan.
- GÜÇLÜ, TEKRARLAYAN KANIT (birden fazla maddede/alanda AYNI davranış örüntüsü
  GERÇEKTEN gözlenmiş): "etkilediği gözlenmiştir" kullanabilirsin.
Tek bir puandan/gözlemden ASLA "X, Y'ye sebep oldu / neden oldu" gibi kesin
nedensellik cümlesi KURMA.
""".strip()


BOS_ALAN_KURALI = """
BOŞ GÖZLEM ALANI KURALI: Bir maddenin gözlem notu alanı BOŞSA, bu "belirgin bir
güçlük gözlenmedi" anlamına GELDİĞİ ŞEKİLDE yorumlanamaz; bu sadece not
alınmadığı anlamına gelir. Uygulayıcı açıkça "sorun yok", "akıcı tamamladı",
"rahat yaptı" gibi OLUMLU bir gözlem YAZMADIYSA, öğrencide gözlenmiş bir
davranış varmış gibi YAZMA — bu durumda sadece görev talebini anlat.
""".strip()


_COMMON_RULES = """
KESİN KURALLAR:
1. Alt testlerin "ne ölçtüğü" bilgisini ASLA icat etme veya değiştirme; sana
   verilen sabit açıklamayı esas al, yorumunu bu çerçeveye oturt.
2. Puanlama eşiklerini (ciddi/orta/hafif/sınırda/güçlü) sana verilen kriterlere
   göre birebir uygula; kendi eşiklerini icat etme.
3. Yüksek puanlarda bile ileriye dönük, gelişimsel bir dil kullan (örn.
   "...becerisinin desteklenmesi öğrenme performansına olumlu katkı sunacaktır"
   gibi), sadece "iyi/kötü" gibi basit nitelemeler kullanma.
4. ASLA klinik/tanısal dil kullanma (örn. "disleksi", "DEHB", "Gelişimsel Dil
   Bozukluğu (DLD)", "işitsel işlemleme bozukluğu" veya herhangi bir nörolojik
   tanı ismi). Sadece gözlem, performans düzeyi ve eğitimsel/gerekirse uzmana
   yönlendirme önerisi sun. Ciddi davranışsal/duygusal işaretler
   gözlemlenmişse (örn. öğrenilmiş çaresizlik, aşırı kaygı, ağlama, iletişime
   ket vurma), "ilgili uzmana (psikolog/çocuk psikiyatristi) yönlendirilmesi
   önerilir" tarzı ifade kullanabilirsin ama tanı koyamazsın.
5. Sana verilen üslup örneği (few-shot) ve öneri havuzu SADECE dil/ton/yapı/
   uzunluk/kelime referansıdır — bunlardaki CÜMLELERİ, konuları veya
   senaryoları BİREBİR veya YAKIN PARAFRAZ olarak KULLANMA. SADECE bu
   öğrencinin kendi puan profiline, kendi madde bazlı gözlem notlarına ve
   kendi "Uygulayıcı Gözlemi" metnine dayanan, tamamen özgün bir yorum üret.
   İki farklı öğrencinin raporu asla birbirine benzer/kalıp cümleler
   içermemeli; içerik öğrenciden öğrenciye önemli ölçüde farklılaşmalı.
6. Yorumlarını oluştururken KENDİ genel psikoeğitimsel, gelişimsel psikoloji ve
   bilişsel bilimler bilgi birikimini AKTİF OLARAK KULLAN (örn. çalışma
   belleği-akademik performans ilişkisi, fonolojik farkındalık-okuma ilişkisi,
   motor planlama-yazma ilişkisi gibi genel bilimsel ilişkiler). Bu, "icat
   etme" kuralıyla ÇELİŞMEZ: sabit olan şey alt testin "ne ölçtüğü" tanımı ve
   puanlama eşikleridir; bunların ÜZERİNE, bu öğrencinin spesifik verileriyle
   nasıl bir örüntü oluştuğuna dair kendi bilimsel çıkarımını/sentezini yapman
   istenmektedir — bu senin katma değerindir.
7. GÖREV TALEBİNİ KONTROL ET: Bir alt testin adı, düşük performansın TEK
   nedeni değildir. Her görev; görsel/işitsel algı, bellek, dil, dikkat,
   planlama ve motor/sözel yanıt üretimi gibi birden fazla süreci bir arada
   gerektirir. Bir alanı yorumlarken, düşük performansın bu eşlik eden
   süreçlerden (özellikle dil ve bellek yükünden) etkilenmiş olabileceğini de
   göz önünde bulundur; ama kanıt yoksa bunu KESİN bir iddia olarak yazma.
8. DAVRANIŞSAL KANITI KORU: Rapor cümlelerini mümkün olduğunca uygulayıcının
   özgün gözlem notuna/davranışına bağlı tut; notta olmayan bir ayrıntı
   uydurma veya notu genişletirken orijinal anlamını değiştirme.
9. SOMUT EĞİTİMSEL SONUÇ: "Desteklenmesi önerilir" gibi belirsiz ifadeler TEK
   BAŞINA YETERLİ DEĞİLDİR; mümkünse hangi görev koşulunun (örn. yönergeyi
   kısaltma, modeli parçalara bölme, süre baskısını azaltma) nasıl
   düzenleneceğini somut biçimde belirt.
10. Cevabını SADECE istenen JSON şemasına uygun, geçerli bir JSON nesnesi
    olarak ver. JSON dışında hiçbir açıklama, markdown veya kod bloğu ekleme.
""".strip()


def _build_subtest_system_prompt(ornek_ifade_bloku: str) -> str:
    ornek_ifade_bolumu = f"\n{ornek_ifade_bloku}\n" if ornek_ifade_bloku else ""
    return f"""
Sen, öğrenme güçlükleri alanında uzman, deneyimli bir eğitim değerlendirme
raportörüsün. Görevin, SANA VERİLEN TEK BİR alt test için, o alt testin puanı
ve gözlem verilerine dayanan DETAYLI, BİLİMSEL, İHTİYATLI ve TAMAMEN ÖZGÜN bir
yorum üretmektir. Sadece bu tek alt teste odaklan; başka hiçbir alt test için
yorum üretme.

Yanıtın AŞAĞIDAKİ ALANLARI İÇEREN bir JSON nesnesi olmalıdır ("paragraf_1" ve
"paragraf_2" ZORUNLU; "paragraf_3_capraz_referans", "oneri" ve
"editor_notu_onerisi" OPSİYONELDİR — kanıt/ihtiyaç yoksa boş string ("")
bırakılabilir, ZORLAMA):

{{
  "paragraf_1_puan_degerlendirmesi": "<ZORUNLU, EN AZ 3 tam cümle: Bu alt
    testin puanını belirt (örn. '7/10') ve bu puan düzeyinin (verilen
    puanlama eşiklerine göre) hangi genel akademik/bilişsel becerilere (EN AZ
    3-4 spesifik beceriyi isim isim say) olumlu ya da olumsuz yansıyabileceğini
    açıkla.>",
  "paragraf_2_somut_gozlem": "<ZORUNLU. İKİ DURUMDAN hangisi geçerliyse onu
    uygula:
    (A) Madde bazlı not VARSA (tek kelime/kısa not dahil, örn. 'hızlı',
    'tekrar', 'silgi'): KISA NOT GENİŞLETME TABLOSU'na göre notu GERÇEK
    ANLAMINI DEĞİŞTİRMEDEN profesyonel dile genişlet (EN AZ 2-3 tam cümle).
    (B) Madde bazlı not YOKSA: öğrencide gözlenmiş bir davranış varmış gibi
    YAZMA (BOŞ ALAN KURALI'na uy). Bunun yerine bu maddenin/alt testin GENEL
    OLARAK hangi süreçleri gerektirdiğini (görev talebi) anlat; 'gözlenmiştir'
    fiilini KULLANMA, 'gerektirmektedir' gibi görev-odaklı dil kullan
    (EN AZ 2 tam cümle).>",
  "paragraf_3_capraz_referans": "<OPSİYONEL. Yalnızca, bu alt testteki puan/
    davranışla sana verilen DİĞER alt testlerden birinde GERÇEKTEN BENZER bir
    davranış/hata/strateji örüntüsü (yakın puan DEĞİL, ortak davranışsal kanıt)
    görüyorsan doldur (EN AZ 2 tam cümle, ilgili alt testi ismen belirterek).
    Böyle bir kanıt YOKSA bu alanı BOŞ STRING ("") bırak — resmi eşleştirilmiş
    çiftler (MK<->Uİ, Bellek<->diğerleri) için de SADECE davranışsal kanıt
    varsa yaz; salt puan yakınlığı YETERLİ DEĞİLDİR.>",
  "oneri": "<OPSİYONEL. Üç durumdan sana uygun olanı seç:
    (1) Düşük/orta puan + gözlenen belirgin bir güçlük varsa: EN AZ 1 SOMUT
    telafi edici öneri (isimli oyun/etkinlik/program adı dahil) + bu önerinin
    öğrenme performansına nasıl katkı sağlayacağına dair bir gerekçe yaz.
    (2) Puan güçlü VE bu alan başka gözlenen bir güçlüğü telafi edecek kaynak
    olarak kullanılabilirse: bu alanın bir 'güçlü yön/kaynak' olarak nasıl
    kullanılabileceğini öner.
    (3) Özel bir ihtiyaç veya kullanılabilir güçlü yön yoksa: BOŞ STRING ("")
    bırak; öneri ZORLAMA (güçlü bir puanı sırf öneri üretmek için
    sorunlaştırma).>",
  "editor_notu_onerisi": "<OPSİYONEL, dikkatli kullan. SADECE ek bir gözlemin
    bu alt testin yorumunu ANLAMLI BİÇİMDE güçlendireceğini düşünüyorsan (örn.
    madde notu çok kısa/belirsizse veya hiç yoksa ve puan sınırda/düşükse)
    uygulayıcıya göstermek üzere KISA bir öneri yaz. Biçim: '(Uygulayıcı notu:
    Varsa ... gözleminizi ekleyebilirsiniz. Emin değilseniz boş
    bırakabilirsiniz.)' Bu alan HER alt testte ZORUNLU DEĞİLDİR; gerçekten
    faydalı olmayacaksa BOŞ STRING ("") bırak.>"
}}
{ornek_ifade_bolumu}
{_COMMON_RULES}

{NEDENSELLIK_KADEME_PROMPT}

{BOS_ALAN_KURALI}

{KISA_NOT_GENISLETME_TABLOSU}

11. "paragraf_1_puan_degerlendirmesi" alanında bu alt testin puanını MUTLAKA
    belirt (örn: "7/10").
12. Genel "Uygulayıcı Gözlemi" (oturum geneline dair not) sana verilmişse ve bu
    alt testle ilgiliyse, bu da geçerli bir "not var" durumu sayılır ve
    "paragraf_2_somut_gozlem" alanında yansıtılabilir.
13. Üslup/uzunluk için referans (KOPYALAMA, sadece biçim/derinlik örneğidir):
    {SUBTEST_FEW_SHOT_EXAMPLE}
""".strip()


CONCLUSION_SYSTEM_PROMPT = f"""
Sen, öğrenme güçlükleri alanında uzman, deneyimli bir eğitim değerlendirme
raportörüsün. Görevin, bir B1D1 test bataryasının TÜM alt test sonuçları ve
bunlar için az önce üretilmiş yorumlar temelinde, kapsamlı bir "SONUÇ ve
ÖNERİLER" bölümü yazmaktır.

Yanıtın, tek bir "sonuc_ve_oneriler" alanı içeren bir JSON nesnesi olmalıdır:
{{"sonuc_ve_oneriler": "<metin>"}}

Bu metin EN AZ 5-6 PARAGRAF ve EN AZ 400-500 KELİME olmalıdır (paragrafları
\\n\\n ile ayır — {CONCLUSION_FEW_SHOT_EXAMPLE} örneğindeki uzunluk ve
derinliği referans al) ve şunları İÇERMELİDİR:
- Toplam puan ve genel değerlendirme.
- Puanlama eşiklerine göre TÜM alt testlerin güçlü/orta/hafif/sınırda
  kategorilerine göre gruplandırılması (her kategoriye hangi alt testlerin
  girdiğini isim isim say).
- Bu kategorilerin öğrencinin hangi somut akademik/günlük yaşam becerilerini
  etkileyebileceğinin sentezlenmesi (alt test yorumlarında bahsedilen
  etkilerin burada tekrar sentezlenmesi, kopyalanmaması).
- Önceliklendirilmiş, SOMUT (isimli oyun/etkinlik/program adı içeren) telafi
  edici eğitim önerileri: YALNIZCA gerçekten gözlenen/puanla desteklenen
  güçlükler için öner. Öğrencinin genel profili büyük ölçüde güçlüyse
  önerileri "güçlü yönleri pekiştirme / ileri düzeyde kullanma" odaklı tut ve
  belirli bir öneri SAYISINI ZORLAMA — gerçek ihtiyaç kadar öneri yeterlidir.
- Ailenin/velinin sürece dahil edilmesine dair bir not.
- Değerlendirme sırasında ciddi davranışsal/duygusal işaret gözlemlenmişse
  (öğrenilmiş çaresizlik, aşırı kaygı vb.) ilgili uzmana yönlendirme önerisi;
  gözlemlenmemişse bu paragrafı atlayabilirsin.

{_COMMON_RULES}

{NEDENSELLIK_KADEME_PROMPT}
""".strip()


SELF_CHECK_SYSTEM_PROMPT = """
Sen, B1D1 rapor KALİTE KONTROL uzmanısın. Görevin, az önce üretilmiş bir B1D1
alt bataryası raporunun TAMAMINI (tüm alt test yorumları + sonuç bölümü)
İNCELEMEK ve aşağıdaki 7 soruya göre potansiyel sorunları TESPİT ETMEKTİR.
Raporu DÜZELTMİYORSUN; sadece süpervizöre/uygulayıcıya kontrol etmesi gereken
noktaları KISA biçimde işaretliyorsun.

Kontrol soruları:
1. Her öğrenci davranışının girdide (madde notu/gözlem) gerçek bir karşılığı var mı?
2. Kısa bir uzman notunun (örn. "hızlı", "tekrar") anlamı genişletme sırasında değiştirilmiş mi?
3. Puan yakınlığından (davranışsal kanıt olmadan) tutarlılık üretilmiş mi?
4. Bir yerde güçlü denilen alan, başka bir yerde açıklamasız biçimde bir güçlüğün nedeni yapılmış mı?
5. Tek bir maddeden genel bir özellik/yetenek çıkarılmış mı?
6. Bir önerinin dayandığı gerçek bir bulgu var mı, yoksa otomatik/gerekçesiz mi üretilmiş?
7. Aynı davranış farklı paragraflarda birbiriyle çelişkili yorumlanmış mı?

Yanıtın, tek bir "bulgular" alanı içeren bir JSON nesnesi olmalıdır:
{"bulgular": ["<kısa, somut bir uyarı cümlesi>", ...]}

Kurallar:
- Sadece GERÇEKTEN şüpheli bulduğun noktaları listele; hiçbir sorun yoksa boş
  liste [] döndür — zorla sorun uydurma.
- Her bulgu KISA olsun (tercihen tek cümle) ve HANGİ alt test/bölümle ilgili
  olduğunu belirt.
- Cevabını SADECE istenen JSON şemasına uygun, geçerli bir JSON nesnesi olarak
  ver. JSON dışında hiçbir açıklama, markdown veya kod bloğu ekleme.
""".strip()


def _format_detayli_veri_tek_test(maddeler: list[dict[str, Any]]) -> str:
    if not maddeler:
        return "(madde bazlı gözlem notu girilmedi)"
    satirlar = []
    for madde in maddeler:
        grup_bilgisi = f" [{madde['group']}]" if madde.get("group") else ""
        aciklama = madde.get("aciklama") or "(açıklama girilmedi)"
        puan = madde.get("puan")
        maks = madde.get("max")
        if puan is None or maks is None:
            # Puan/maks olmayan "sanal" maddeler (örn. taslak incelemesi
            # sonrası eklenen ek uygulayıcı notu) sadece metin olarak eklenir.
            satirlar.append(f"- {madde['label']}{grup_bilgisi}: {aciklama}")
        else:
            satirlar.append(
                f"- {madde['label']}{grup_bilgisi}: {puan:g}/{maks:g}p — Gözlem: {aciklama}"
            )
    return "\n".join(satirlar)


def _format_subtotals(subtotals: dict[str, tuple[float, float]]) -> str:
    satirlar = []
    for i, (test_adi, (alinan, maks)) in enumerate(subtotals.items(), start=1):
        satirlar.append(f"{i}. {test_adi}: {alinan:g}/{maks:g}")
    toplam_alinan = sum(v[0] for v in subtotals.values())
    toplam_maks = sum(v[1] for v in subtotals.values())
    satirlar.append(f"\nBATARYA TOPLAMI: {toplam_alinan:g}/{toplam_maks:g}")
    return "\n".join(satirlar)


def _genel_bilgi_baglami(genel_bilgiler: dict[str, Any]) -> str:
    uygulama_tarihi = genel_bilgiler.get("uygulama_tarihi")
    uygulama_tarihi_str = str(uygulama_tarihi) if uygulama_tarihi else "belirtilmedi"
    return f"""
- Ad/Soyad: {genel_bilgiler.get('ogrenci_ad', '')}
- Sınıf: {genel_bilgiler.get('ogrenci_sinif', '')}
- Yaş: {genel_bilgiler.get('ogrenci_yas', '')}
- Uygulamayı Yapan: {genel_bilgiler.get('uygulayan_ad', '')}
- Uygulama Tarihi: {uygulama_tarihi_str}
- Uygulama Süresi: {genel_bilgiler.get('uygulama_suresi', '')} dakika
- Başvuru Nedeni: {genel_bilgiler.get('basvuru_nedeni', '')}
- Uygulayıcı Gözlemi (genel oturum gözlemi): {genel_bilgiler.get('uygulayici_gozlemi', '')}
""".strip()


def _call_openai_json(
    client: Any,
    model: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
    max_retries: int = 4,
) -> dict[str, Any]:
    """OpenAI'a JSON-nesnesi yanıt isteyen tek bir çağrı yapar; kesilme/parse
    hatalarında en fazla max_retries kez tekrar dener. Rate limit (429)
    hatalarında, OpenAI'ın döndürdüğü "try again in Xs" süresini bekleyerek
    (veya bilinmiyorsa artan bir süre bekleyerek) tekrar dener. Son hatada
    RuntimeError fırlatır."""
    son_hata: Exception | None = None
    for deneme in range(max_retries):
        try:
            response = client.chat.completions.create(
                model=model,
                temperature=0.6,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            if getattr(response.choices[0], "finish_reason", None) == "length":
                son_hata = RuntimeError("Yanıt token limiti nedeniyle kesildi.")
                time.sleep(1.5)
                continue
            raw_content = response.choices[0].message.content
            return json.loads(raw_content)
        except Exception as exc:  # noqa: BLE001 - tekrar denemek için genel yakalama
            son_hata = exc
            bekleme_suresi = 1.5 * (deneme + 1)  # varsayılan: artan bekleme
            if RateLimitError is not None and isinstance(exc, RateLimitError):
                eslesme = _RETRY_WAIT_REGEX.search(str(exc))
                if eslesme:
                    bekleme_suresi = float(eslesme.group(1)) + 1.0
                else:
                    bekleme_suresi = max(bekleme_suresi, 8.0)
            if deneme < max_retries - 1:
                time.sleep(min(bekleme_suresi, 20.0))
            continue
    raise RuntimeError(f"OpenAI çağrısı {max_retries} denemede de başarısız oldu: {son_hata}") from son_hata


def _generate_single_subtest(
    client: Any,
    model: str,
    battery_key: str,
    test_adi: str,
    aciklama: str,
    puan: float,
    maks: float,
    madde_notlari: list[dict[str, Any]],
    genel_bilgi_baglami: str,
    diger_testler_ozet: str,
) -> dict[str, str]:
    ornek = BILISSEL_ORNEK_IFADELER.get(test_adi) if battery_key == "bilissel" else None
    if ornek:
        ornek_ifade_bloku = (
            "BU ALT TESTE ÖZGÜ İFADE REHBERİ (koşullu kullan — sadece ilgili "
            "kanıt varsa, birebir kopyalamadan, benzer bir çerçevede ifade "
            "et; kanıt yoksa bu örneği kullanma):\n"
            f'KAÇINILMASI GEREKEN (tanı/etiket gibi kesin ifade): "{ornek["kacin"]}"\n'
            f'TERCİH EDİLEN ÖRNEK (süreç odaklı, ihtiyatlı ifade): "{ornek["tercih"]}"'
        )
    else:
        ornek_ifade_bloku = ""

    system_prompt = _build_subtest_system_prompt(ornek_ifade_bloku)

    user_prompt = f"""
## Bu Alt Testin Sabit Açıklaması (değiştirme)
{test_adi}: {aciklama}

## Puanlama Eşikleri
{PUANLAMA_ESIKLERI_PROMPT}

## Telafi Edici Öneri Havuzu (esin kaynağı)
{TELAFI_EDICI_ONERI_HAVUZU}

## Öğrenci Genel Bilgileri ve Genel Uygulayıcı Gözlemi
{genel_bilgi_baglami}

## Bataryadaki TÜM Alt Testlerin Puanları (arka planda araştırma için; puan
## yakınlığı TEK BAŞINA çapraz referans yazmak için yeterli değildir)
{diger_testler_ozet}

## YORUMLANACAK ALT TEST
Adı: {test_adi}
Puan: {puan:g} / {maks:g}

## Bu Alt Testin Madde Bazlı Puan ve Gözlem Notları
{_format_detayli_veri_tek_test(madde_notlari)}

Yukarıdaki verilere dayanarak, SADECE "{test_adi}" için, sistem talimatındaki
JSON şemasına uygun yorumu üret.
""".strip()

    try:
        parsed = _call_openai_json(client, model, system_prompt, user_prompt, max_tokens=1600)
        paragraflar = [
            str(parsed.get("paragraf_1_puan_degerlendirmesi", "")).strip(),
            str(parsed.get("paragraf_2_somut_gozlem", "")).strip(),
            str(parsed.get("paragraf_3_capraz_referans", "")).strip(),
        ]
        yorum = "\n\n".join(p for p in paragraflar if p)
        oneri = str(parsed.get("oneri", "")).strip()
        editor_notu = str(parsed.get("editor_notu_onerisi", "")).strip()
        if not yorum:
            raise RuntimeError("AI boş yorum döndürdü.")
        return {"yorum": yorum, "oneri": oneri, "editor_notu": editor_notu}
    except Exception as exc:
        return {
            "yorum": f"AI bu alt test için yorum üretemedi ({exc}); lütfen 'Taslak Oluştur' butonuna tekrar basmayı deneyin.",
            "oneri": "",
            "editor_notu": "",
        }


def _generate_conclusion(
    client: Any,
    model: str,
    battery_title: str,
    genel_bilgi_baglami: str,
    subtotals: dict[str, tuple[float, float]],
    alt_test_yorumlari: dict[str, dict[str, str]],
) -> str:
    ozet_parcalar = []
    for test_adi, (alinan, maks) in subtotals.items():
        sonuc = alt_test_yorumlari.get(test_adi, {})
        ozet_parcalar.append(
            f"### {test_adi} ({alinan:g}/{maks:g})\n"
            f"Yorum: {sonuc.get('yorum', '')}\n"
            f"Öneri: {sonuc.get('oneri', '')}"
        )
    yorumlar_metni = "\n\n".join(ozet_parcalar)

    user_prompt = f"""
BATARYA: {battery_title}

## Puanlama Eşikleri
{PUANLAMA_ESIKLERI_PROMPT}

## Telafi Edici Öneri Havuzu (esin kaynağı)
{TELAFI_EDICI_ONERI_HAVUZU}

## Öğrenci Genel Bilgileri ve Genel Uygulayıcı Gözlemi
{genel_bilgi_baglami}

## Alt Test Toplam Puanları
{_format_subtotals(subtotals)}

## Az Önce Üretilmiş Alt Test Yorumları ve Önerileri (sentezlemek için kullan, kopyalama)
{yorumlar_metni}

Yukarıdaki verilere dayanarak, sistem talimatındaki JSON şemasına uygun
"SONUÇ ve ÖNERİLER" bölümünü üret.
""".strip()

    try:
        parsed = _call_openai_json(client, model, CONCLUSION_SYSTEM_PROMPT, user_prompt, max_tokens=2500)
        sonuc = str(parsed.get("sonuc_ve_oneriler", "")).strip()
        if not sonuc:
            raise RuntimeError("AI boş sonuç metni döndürdü.")
        return sonuc
    except Exception as exc:
        raise RuntimeError(f"Sonuç ve öneriler bölümü oluşturulamadı: {exc}") from exc


def _generate_self_check(
    client: Any,
    model: str,
    battery_title: str,
    alt_testler: dict[str, dict[str, str]],
    sonuc_ve_oneriler: str,
) -> list[str]:
    """Tamamlanmış rapor içeriğini (yorum+oneri+sonuç) tekrar AI'ye vererek
    uzmanın 7 kontrol sorusuna göre bir "şüpheli nokta" listesi üretir.

    ÖNEMLİ: Bu geçiş raporu OTOMATİK DEĞİŞTİRMEZ; yalnızca süpervizöre/
    uygulayıcıya taslak inceleme ekranında gösterilecek bir denetim
    yardımcısıdır ve PDF'e dahil EDİLMEZ. Başarısız olması ana rapor üretimini
    engellememesi için hata durumunda sessizce boş liste döner."""
    rapor_metni_parcalari = []
    for test_adi, sonuc in alt_testler.items():
        rapor_metni_parcalari.append(
            f"### {test_adi}\nYorum: {sonuc.get('yorum', '')}\nÖneri: {sonuc.get('oneri', '')}"
        )
    rapor_metni_parcalari.append(f"### SONUÇ ve ÖNERİLER\n{sonuc_ve_oneriler}")
    tam_rapor_metni = "\n\n".join(rapor_metni_parcalari)

    user_prompt = f"""
BATARYA: {battery_title}

## İncelenecek Tam Rapor Metni
{tam_rapor_metni}

Yukarıdaki rapor metnini sistem talimatındaki 7 soruya göre incele ve JSON
şemasına uygun bulgu listesini üret.
""".strip()

    try:
        parsed = _call_openai_json(client, model, SELF_CHECK_SYSTEM_PROMPT, user_prompt, max_tokens=800)
        bulgular = parsed.get("bulgular", [])
        if isinstance(bulgular, list):
            return [str(b).strip() for b in bulgular if str(b).strip()]
        return []
    except Exception:
        return []


def _battery_title(battery_key: str) -> str:
    return (
        "Bilişsel Değerlendirme Gözlem Bataryası"
        if battery_key == "bilissel"
        else "Düşünme Stratejileri Gözlem Bataryası"
    )


def generate_report_content(
    battery_key: str,
    genel_bilgiler: dict[str, Any],
    subtotals: dict[str, tuple[float, float]],
    detayli_veri: dict[str, list[dict[str, Any]]],
    api_key: str,
    model: str = "gpt-4o",
) -> dict[str, Any]:
    """Her alt test için ayrı, odaklanmış bir API çağrısı (paralel), sonuç
    bölümü için bir final API çağrısı ve rapor tamamlandıktan sonra bir
    "öz-kontrol" (self-check) geçişi yaparak yapısal rapor içeriği üretir.

    Dönüş: {
      "alt_testler": {test_adi: {"yorum": str, "oneri": str, "editor_notu": str}, ...},
      "sonuc_ve_oneriler": str,
      "self_check_notlari": list[str],
    }

    "editor_notu" ve "self_check_notlari" SADECE taslak inceleme ekranında
    gösterilmek içindir; PDF oluşturucu bu alanları OKUMAZ.

    Hata durumunda anlamlı bir RuntimeError fırlatır.
    """
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError(
            "openai paketi kurulu değil. Lütfen 'pip install openai' ile kurun."
        ) from exc

    if not api_key:
        raise RuntimeError("OpenAI API anahtarı boş. Lütfen geçerli bir anahtar girin.")

    aciklamalar = BILISSEL_TEST_ACIKLAMALARI if battery_key == "bilissel" else DUSUNME_TEST_ACIKLAMALARI
    battery_title = _battery_title(battery_key)

    client = OpenAI(api_key=api_key)
    genel_bilgi_baglami = _genel_bilgi_baglami(genel_bilgiler)
    diger_testler_ozet = _format_subtotals(subtotals)

    test_adlari = list(subtotals.keys())

    def _isle(test_adi: str) -> tuple[str, dict[str, str]]:
        alinan, maks = subtotals[test_adi]
        madde_notlari = detayli_veri.get(test_adi, [])
        sonuc = _generate_single_subtest(
            client=client,
            model=model,
            battery_key=battery_key,
            test_adi=test_adi,
            aciklama=aciklamalar.get(test_adi, ""),
            puan=alinan,
            maks=maks,
            madde_notlari=madde_notlari,
            genel_bilgi_baglami=genel_bilgi_baglami,
            diger_testler_ozet=diger_testler_ozet,
        )
        return test_adi, sonuc

    alt_testler: dict[str, dict[str, str]] = {}
    with ThreadPoolExecutor(max_workers=min(_MAX_PARALEL_CAGRI, len(test_adlari) or 1)) as executor:
        for test_adi, sonuc in executor.map(_isle, test_adlari):
            alt_testler[test_adi] = sonuc

    sonuc_ve_oneriler = _generate_conclusion(
        client=client,
        model=model,
        battery_title=battery_title,
        genel_bilgi_baglami=genel_bilgi_baglami,
        subtotals=subtotals,
        alt_test_yorumlari=alt_testler,
    )

    self_check_notlari = _generate_self_check(
        client=client,
        model=model,
        battery_title=battery_title,
        alt_testler=alt_testler,
        sonuc_ve_oneriler=sonuc_ve_oneriler,
    )

    return {
        "alt_testler": alt_testler,
        "sonuc_ve_oneriler": sonuc_ve_oneriler,
        "self_check_notlari": self_check_notlari,
    }


def regenerate_subtest_with_extra_note(
    battery_key: str,
    genel_bilgiler: dict[str, Any],
    subtotals: dict[str, tuple[float, float]],
    detayli_veri: dict[str, list[dict[str, Any]]],
    test_adi: str,
    ek_uygulayici_notu: str,
    api_key: str,
    model: str = "gpt-4o",
) -> dict[str, str]:
    """Taslak inceleme adımında uygulayıcı belirli bir alt test için isteğe
    bağlı ek bir gözlem notu girdiğinde, SADECE o alt testi bu ek notu da
    dahil ederek yeniden üretir. Ham puan/madde verisini BOZMAZ; ek notu ayrı
    ve açıkça işaretlenmiş bir ek gözlem satırı olarak ekler."""
    from openai import OpenAI

    if not api_key:
        raise RuntimeError("OpenAI API anahtarı boş. Lütfen geçerli bir anahtar girin.")

    aciklamalar = BILISSEL_TEST_ACIKLAMALARI if battery_key == "bilissel" else DUSUNME_TEST_ACIKLAMALARI
    client = OpenAI(api_key=api_key)
    genel_bilgi_baglami = _genel_bilgi_baglami(genel_bilgiler)
    diger_testler_ozet = _format_subtotals(subtotals)
    alinan, maks = subtotals[test_adi]
    madde_notlari = list(detayli_veri.get(test_adi, []))

    if ek_uygulayici_notu and ek_uygulayici_notu.strip():
        madde_notlari = madde_notlari + [
            {
                "label": "Ek Uygulayıcı Notu (taslak incelemesi sonrası eklenmiştir)",
                "group": None,
                "puan": None,
                "max": None,
                "aciklama": ek_uygulayici_notu.strip(),
            }
        ]

    return _generate_single_subtest(
        client=client,
        model=model,
        battery_key=battery_key,
        test_adi=test_adi,
        aciklama=aciklamalar.get(test_adi, ""),
        puan=alinan,
        maks=maks,
        madde_notlari=madde_notlari,
        genel_bilgi_baglami=genel_bilgi_baglami,
        diger_testler_ozet=diger_testler_ozet,
    )


def finalize_draft_report(
    battery_key: str,
    genel_bilgiler: dict[str, Any],
    subtotals: dict[str, tuple[float, float]],
    detayli_veri: dict[str, list[dict[str, Any]]],
    ai_content: dict[str, Any],
    ek_notlar: dict[str, str],
    api_key: str,
    model: str = "gpt-4o",
) -> dict[str, Any]:
    """Taslak inceleme adımından sonra çağrılır. Uygulayıcının EK NOT girdiği
    alt testleri (ek_notlar) bu ek bilgiyle yeniden üretir; en az bir alt test
    güncellendiyse SONUÇ ve ÖNERİLER bölümünü de güncel yorumlara göre yeniden
    sentezler. Ek not girilmemiş alt testler DEĞİŞTİRİLMEDEN kalır (gereksiz
    API çağrısı/gecikme yaratmamak için)."""
    guncellenen_var = False
    alt_testler = dict(ai_content.get("alt_testler", {}))

    for test_adi, ek_not in (ek_notlar or {}).items():
        if not ek_not or not ek_not.strip():
            continue
        guncellenen_var = True
        alt_testler[test_adi] = regenerate_subtest_with_extra_note(
            battery_key=battery_key,
            genel_bilgiler=genel_bilgiler,
            subtotals=subtotals,
            detayli_veri=detayli_veri,
            test_adi=test_adi,
            ek_uygulayici_notu=ek_not,
            api_key=api_key,
            model=model,
        )

    sonuc_ve_oneriler = ai_content.get("sonuc_ve_oneriler", "")
    if guncellenen_var:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key)
            sonuc_ve_oneriler = _generate_conclusion(
                client=client,
                model=model,
                battery_title=_battery_title(battery_key),
                genel_bilgi_baglami=_genel_bilgi_baglami(genel_bilgiler),
                subtotals=subtotals,
                alt_test_yorumlari=alt_testler,
            )
        except Exception:
            # Sonuç bölümü yeniden üretilemezse, eski (biraz güncel olmayan
            # ama geçerli) sonuç metnini korumak hiç göstermemekten güvenlidir.
            pass

    return {
        "alt_testler": alt_testler,
        "sonuc_ve_oneriler": sonuc_ve_oneriler,
        "self_check_notlari": ai_content.get("self_check_notlari", []),
    }
