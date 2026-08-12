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

Kavramsal olarak ilişkili alt test çiftleri (puan tutarlılığı kontrolü bu çiftler için mutlaka yapılmalı ve raporda "tutarlı" / "tutarsız" ifadesiyle açıkça belirtilmelidir):
- Mekansal Konum (MK) <-> Uzamsal İlişkiler (Uİ)
- Bellek <-> Kavram Formasyonu, Akıl Yürütme, Problem Çözme (bellek zayıflığı diğer üçünü de etkileyebilir)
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
# ÜSLUP/TON REFERANSI İÇİN FEW-SHOT ÖRNEKLER
# (Onaylı raporlardan alınmış, isimler anonimleştirilmiş kısa alıntılardır.
#  Bunlar AI'a SADECE dil/ton/yapı referansı olarak verilir; öğrenciye özgü
#  hiçbir bilgi (isim, tarih) içermez ve doğrudan kopyalanmamalıdır.)
# ---------------------------------------------------------------------------
SUBTEST_FEW_SHOT_EXAMPLE = """
Örnek (TAM UZUNLUKTA bir alt test yorumu — üslup/ton/yapı/DETAY SEVİYESİ referansıdır,
KOPYALAMA, konusu farklı olabilir):

paragraf_1_puan_degerlendirmesi: "Öğrencinin Şekil-Zemin Algısı alt testinden elde
ettiği puan 4/10'dur. Öğrencinin elde ettiği puanın; özellikle seçici dikkat, harf
tanıma, ayırt edicilik ve görsel bilgiyi işleme ile ilgili akademik beceriler
üzerindeki öğrenme deneyimlerine olumsuz yansıyabilecek düzeyde olduğu
değerlendirilmiştir. Bu alandaki güçlüğün özellikle satır takibi, kelime ayırt etme
ve karmaşık görsel materyalde hedef bilgiyi bulma becerilerinde performans
kayıplarına yol açabileceği düşünülmektedir."

paragraf_2_somut_gozlem: "Uygulama sırasında öğrencinin ilgili şekli bulmakta
gecikme yaşadığı, dikkat dağıtıcı uyaranlara yöneldiği ve 3. soruda hedef nesne
dışında iki fazladan şekli işaretlediği gözlemlenmiştir; bu durum, uygulayıcı
gözleminde belirtilen 'dikkatin kolay dağılması' notuyla örtüşmektedir."

paragraf_3_capraz_referans: "Öğrencinin bu alt testten aldığı puan ve gözlemler
doğrultusunda, değerlendirilen diğer alt testlerden Şekil Değişmezliği alt testinde
de görsel ayrıntıları fark etmede benzer bir güçlük sergilediği, bu nedenle iki alt
test arasında tutarlılık gözlendiği değerlendirilmiştir."

oneri: "Bu sebepten telafi edici eğitim programında görsel dikkat ve ayırt etme
becerilerini güçlendirmek amacıyla bulmaca çalışmaları, 'Bak bakalım ne değişti?'
tarzı dikkat oyunları ve takistoskop çalışmalarına yer verilmesi, öğrencinin öğrenme
performansı üzerinde olumlu katkı sağlayacaktır."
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


_COMMON_RULES = """
KESİN KURALLAR:
1. Alt testlerin "ne ölçtüğü" bilgisini ASLA icat etme veya değiştirme; sana
   verilen sabit açıklamayı esas al, yorumunu bu çerçeveye oturt.
2. Puanlama eşiklerini (ciddi/orta/hafif/sınırda/güçlü) sana verilen kriterlere
   göre birebir uygula; kendi eşiklerini icat etme.
3. Yüksek puanlarda bile ileriye dönük, gelişimsel bir dil kullan (örn.
   "...becerisinin desteklenmesi öğrenme performansına olumlu katkı sunacaktır"
   gibi), sadece "iyi/kötü" gibi basit nitelemeler kullanma.
4. ASLA klinik tanı koyma (örn. "disleksi", "DEHB" gibi tanı isimleri kullanma).
   Sadece gözlem, performans düzeyi ve eğitimsel/gerekirse uzmana yönlendirme
   önerisi sun. Ciddi davranışsal/duygusal işaretler gözlemlenmişse (örn.
   öğrenilmiş çaresizlik, aşırı kaygı, ağlama, iletişime ket vurma), "ilgili
   uzmana (psikolog/çocuk psikiyatristi) yönlendirilmesi önerilir" tarzı ifade
   kullanabilirsin ama tanı koyamazsın.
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
7. Cevabını SADECE istenen JSON şemasına uygun, geçerli bir JSON nesnesi olarak
   ver. JSON dışında hiçbir açıklama, markdown veya kod bloğu ekleme.
""".strip()


SUBTEST_SYSTEM_PROMPT = f"""
Sen, öğrenme güçlükleri alanında uzman, deneyimli bir eğitim değerlendirme
raportörüsün. Görevin, SANA VERİLEN TEK BİR alt test için, o alt testin puanı
ve gözlem verilerine dayanan UZUN, DETAYLI, BİLİMSEL ve TAMAMEN ÖZGÜN bir yorum
üretmektir. Sadece bu tek alt teste odaklan; başka hiçbir alt test için yorum
üretme.

Yanıtın AŞAĞIDAKİ 4 ALANI İÇEREN bir JSON nesnesi olmalıdır. HER ALAN ZORUNLUDUR
ve HER ALAN EN AZ 3 TAM, DOLGUN CÜMLE içermelidir (kısa/tek cümlelik yanıtlar
KESİNLİKLE KABUL EDİLEMEZ — {SUBTEST_FEW_SHOT_EXAMPLE} örneğindeki uzunluk ve
derinliği referans al):

{{
  "paragraf_1_puan_degerlendirmesi": "<EN AZ 3 tam cümle: Bu alt testin puanını
    belirt (örn. '7/10') ve bu puan düzeyinin (verilen puanlama eşiklerine göre)
    hangi genel akademik/bilişsel becerilere (EN AZ 3-4 spesifik beceriyi isim
    isim say) olumlu ya da olumsuz yansıyabileceğini açıkla.>",
  "paragraf_2_somut_gozlem": "<EN AZ 2-3 tam cümle: Bu alt testin madde bazlı
    gözlem notlarına VE varsa genel 'Uygulayıcı Gözlemi' metnine dayanarak,
    uygulama sırasında NE gözlemlendiğini somut ve spesifik biçimde anlat
    (hangi soruda ne oldu, hangi davranış sergilendi). Madde bazlı not yoksa,
    bu paragrafı puan düzeyine dayalı makul ama somut bir çıkarımla oluştur.>",
  "paragraf_3_capraz_referans": "<EN AZ 2-3 tam cümle: Bu alt testin puanının/
    gözlemlerinin, sana verilen DİĞER alt testlerden EN AZ 1'ini (mümkünse
    kavramsal olarak ilişkili olanı, ismen belirterek) nasıl etkileyebileceğini
    veya onunla nasıl bir tutarlılık/tutarsızlık ilişkisi gösterdiğini açıkla.
    Resmi eşleştirilmiş çiftler (MK<->Uİ, Bellek<->diğerleri) için bu ZORUNLUDUR;
    diğer alt testler için de mantıklı bir bağlantı bul (örn. dil becerileri
    birbirini etkiler, dikkat becerileri birbirini etkiler, motor beceriler
    birbirini etkiler).>",
  "oneri": "<EN AZ 2 tam cümle: EN AZ 1, mümkünse 2 SOMUT telafi edici eğitim
    önerisi (isimli oyun/etkinlik/program adı dahil; verilen öneri havuzundan
    seçebilir veya benzer nitelikte kendi önerini üretebilirsin) VE bu önerinin
    öğrencinin öğrenme performansına nasıl katkı sağlayacağına dair bir
    gerekçe.>"
}}

{_COMMON_RULES}
8. "paragraf_1_puan_degerlendirmesi" alanında bu alt testin puanını MUTLAKA
   belirt (örn: "7/10").
9. Genel "Uygulayıcı Gözlemi" (oturum geneline dair not) sana verilmişse ve bu
   alt testle ilgiliyse, "paragraf_2_somut_gozlem" alanında bunu yansıt.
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
- Önceliklendirilmiş, EN AZ 3 SOMUT (isimli oyun/etkinlik/program adı içeren)
  telafi edici eğitim programı önerisi.
- Ailenin/velinin sürece dahil edilmesine dair bir not.
- Değerlendirme sırasında ciddi davranışsal/duygusal işaret gözlemlenmişse
  (öğrenilmiş çaresizlik, aşırı kaygı vb.) ilgili uzmana yönlendirme önerisi;
  gözlemlenmemişse bu paragrafı atlayabilirsin.

{_COMMON_RULES}
""".strip()


def _format_detayli_veri_tek_test(maddeler: list[dict[str, Any]]) -> str:
    if not maddeler:
        return "(madde bazlı gözlem notu girilmedi)"
    satirlar = []
    for madde in maddeler:
        grup_bilgisi = f" [{madde['group']}]" if madde.get("group") else ""
        aciklama = madde.get("aciklama") or "(açıklama girilmedi)"
        satirlar.append(
            f"- {madde['label']}{grup_bilgisi}: {madde['puan']:g}/{madde['max']:g}p — Gözlem: {aciklama}"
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
    user_prompt = f"""
## Bu Alt Testin Sabit Açıklaması (değiştirme)
{test_adi}: {aciklama}

## Puanlama Eşikleri
{PUANLAMA_ESIKLERI_PROMPT}

## Telafi Edici Öneri Havuzu (esin kaynağı)
{TELAFI_EDICI_ONERI_HAVUZU}

## Üslup/Uzunluk Referansı (KOPYALAMA)
{SUBTEST_FEW_SHOT_EXAMPLE}

## Öğrenci Genel Bilgileri ve Genel Uygulayıcı Gözlemi
{genel_bilgi_baglami}

## Bataryadaki TÜM Alt Testlerin Puanları (çapraz referans için)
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
        parsed = _call_openai_json(client, model, SUBTEST_SYSTEM_PROMPT, user_prompt, max_tokens=1500)
        paragraflar = [
            str(parsed.get("paragraf_1_puan_degerlendirmesi", "")).strip(),
            str(parsed.get("paragraf_2_somut_gozlem", "")).strip(),
            str(parsed.get("paragraf_3_capraz_referans", "")).strip(),
        ]
        yorum = "\n\n".join(p for p in paragraflar if p)
        oneri = str(parsed.get("oneri", "")).strip()
        if not yorum:
            raise RuntimeError("AI boş yorum döndürdü.")
        return {"yorum": yorum, "oneri": oneri}
    except Exception as exc:
        return {
            "yorum": f"AI bu alt test için yorum üretemedi ({exc}); lütfen 'Rapor Oluştur' butonuna tekrar basmayı deneyin.",
            "oneri": "",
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


def generate_report_content(
    battery_key: str,
    genel_bilgiler: dict[str, Any],
    subtotals: dict[str, tuple[float, float]],
    detayli_veri: dict[str, list[dict[str, Any]]],
    api_key: str,
    model: str = "gpt-4o",
) -> dict[str, Any]:
    """Her alt test için ayrı, odaklanmış bir API çağrısı (paralel) ve sonuç
    bölümü için bir final API çağrısı yaparak yapısal rapor içeriği üretir.

    Dönüş: {"alt_testler": {test_adi: {"yorum": str, "oneri": str}, ...},
            "sonuc_ve_oneriler": str}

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
    battery_title = (
        "Bilişsel Değerlendirme Gözlem Bataryası"
        if battery_key == "bilissel"
        else "Düşünme Stratejileri Gözlem Bataryası"
    )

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

    return {"alt_testler": alt_testler, "sonuc_ve_oneriler": sonuc_ve_oneriler}
