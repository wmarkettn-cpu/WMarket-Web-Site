# Generates the WMARKET quick user guide (FR + AR) as HTML, printed to PDF by Edge headless.
import pathlib, subprocess, sys

OUT = pathlib.Path(sys.argv[1])
LOGO = "file:///C:/DEV/WMarket-Web-Site/frontend/public/logo-192.png"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
HERE = pathlib.Path(__file__).parent

CSS = """
@page { size: A4; margin: 14mm 14mm 16mm; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: 'Segoe UI', Tahoma, Arial, sans-serif; color: #1a1a1a; font-size: 10.4pt; line-height: 1.5; margin: 0; }
.cover { background: #0a0a0a; color: #fff; border-radius: 6px; padding: 26px 28px 24px; margin-bottom: 18px; position: relative; overflow: hidden; }
.cover:after { content: ""; position: absolute; inset-inline-end: -40px; top: -40px; width: 180px; height: 180px; background: #FFD300; border-radius: 50%; opacity: .95; }
.brand { display: flex; align-items: center; gap: 12px; position: relative; z-index: 1; }
.brand img { width: 46px; height: 46px; border-radius: 8px; }
.brand span { font-size: 24pt; font-weight: 800; letter-spacing: 1px; }
.brand b { color: #FFD300; }
.cover h1 { font-size: 22pt; margin: 16px 0 4px; text-transform: uppercase; letter-spacing: .5px; position: relative; z-index: 1; }
.cover p { margin: 0; color: #cfcfcf; position: relative; z-index: 1; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; position: relative; z-index: 1; }
.chip { background: #FFD300; color: #0a0a0a; font-weight: 700; font-size: 9pt; padding: 4px 10px; border-radius: 999px; }
.chip.o { background: transparent; color: #FFD300; border: 1px solid #FFD300; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.card { border: 1px solid #e3e3e3; border-radius: 6px; padding: 12px 14px; break-inside: avoid; }
.card.full { grid-column: 1 / -1; }
h2 { font-size: 12.5pt; margin: 0 0 6px; display: flex; align-items: center; gap: 8px; text-transform: uppercase; letter-spacing: .3px; }
h2 .n { background: #0a0a0a; color: #FFD300; font-size: 10pt; min-width: 24px; height: 24px; border-radius: 4px; display: inline-flex; align-items: center; justify-content: center; }
ol, ul { margin: 4px 0 0; padding-inline-start: 18px; }
li { margin: 2px 0; }
.btn { display: inline-block; background: #0a0a0a; color: #FFD300; font-family: Consolas, monospace; font-size: 8.6pt; font-weight: 700; padding: 0 6px; border-radius: 3px; white-space: nowrap; direction: ltr; unicode-bidi: isolate; }
.tip { background: #fff8cc; border-inline-start: 4px solid #FFD300; padding: 6px 10px; margin-top: 8px; font-size: 9.4pt; border-radius: 3px; }
.steps { display: flex; gap: 6px; flex-wrap: wrap; margin: 6px 0 2px; }
.steps span { border: 1px solid #0a0a0a; border-radius: 999px; padding: 1px 9px; font-size: 9pt; font-weight: 600; }
.steps span.c { background: #eee; border-color: #bbb; color: #666; }
.foot { margin-top: 14px; background: #0a0a0a; color: #fff; border-radius: 6px; padding: 14px 18px; display: grid; grid-template-columns: repeat(4, auto); gap: 10px 18px; justify-content: space-between; break-inside: avoid; }
.foot div { font-size: 9.4pt; }
.foot b { color: #FFD300; display: block; font-size: 8.4pt; text-transform: uppercase; letter-spacing: .5px; }
.ltr { direction: ltr; unicode-bidi: isolate; white-space: nowrap; }
.pb { break-before: page; }
body[dir=rtl] { font-size: 10.4pt; line-height: 1.55; }
[dir=rtl] h2, [dir=rtl] .cover h1 { letter-spacing: 0; }
"""

def B(label):
    return f'<span class="btn">{label}</span>'

def L(text):
    return f'<span class="ltr">{text}</span>'

FR = dict(
    lang="fr", dir="ltr", title="WMARKET — Guide rapide client",
    cover=("Guide rapide", "Commander sur wmarket.tn en quelques minutes : compte, commande, suivi, fidélité."),
    chips=["Livraison partout en Tunisie · 24–72h", "8 DT · gratuite dès 500 DT", "Paiement en espèces à la livraison"],
    sections=[
        ("Créer ton compte", f"""
<p>Un compte est nécessaire pour commander. Il te permet aussi de suivre tes commandes et de cumuler des points.</p>
<ol><li>Va sur {L('<b>wmarket.tn</b>')} et clique sur l'icône <b>👤</b> en haut à droite.</li>
<li>Inscris-toi avec ton <b>e-mail + mot de passe</b> ou en un clic avec <b>Google</b>.</li>
<li>C'est fait : <b>50 points fidélité</b> sont offerts à l'inscription.</li></ol>"""),
        ("Trouver un produit", f"""
<ul><li><b>Recherche</b> : tape un mot dans la barre {B('Rechercher...')} puis Entrée.</li>
<li><b>Catégories</b> : Chaussures, Électronique, Mode &amp; Accessoires, Beauté &amp; Parfums, Sport &amp; Loisirs.</li>
<li><b>Filtres</b> : sous-catégorie et tri (prix, nouveautés). Pour les chaussures : état, pointure et marque.</li></ul>
<div class="tip">Clique sur <b>♥</b> pour garder un produit dans <b>Mes favoris</b>.</div>"""),
        ("Ajouter au panier", f"""
<ol><li>Ouvre la fiche du produit.</li>
<li>Choisis la <b>pointure / l'option</b> (les tailles épuisées sont grisées) et la quantité.</li>
<li>Clique sur {B('Ajouter au panier')}.</li>
<li>Dans le panier (icône 🛒) : modifie les quantités avec <b>− / +</b>, retire un article avec 🗑, puis clique sur {B('Commander')}.</li></ol>"""),
        ("Passer la commande", f"""
<ol><li>Choisis une adresse enregistrée ou remplis : <b>nom complet, téléphone, gouvernorat, localité</b>, délégation, ville, code postal (4 chiffres) et <b>adresse détaillée</b> (rue, numéro, étage…).</li>
<li>Coche <i>« Enregistrer cette adresse »</i> pour ne plus la retaper.</li>
<li>Ajoute une note pour le livreur si besoin, et utilise tes points fidélité si tu le souhaites.</li>
<li>Vérifie le récapitulatif et clique sur {B('Confirmer · total')}.</li></ol>
<div class="tip">Tu reçois un <b>numéro de commande</b>. WMARKET t'appelle au numéro indiqué pour confirmer : garde ton téléphone à portée de main.</div>"""),
        ("Suivre, modifier ou annuler", f"""
<p>Icône <b>👤</b> → <b>Mes commandes</b>, puis {B('Suivi de la commande')}.</p>
<div class="steps"><span>En attente</span><span>Confirmée</span><span>Expédiée</span><span>Livrée</span><span class="c">Annulée</span></div>
<ul><li>Tant que la commande est <b>« En attente »</b>, clique sur {B('Modifier')} (articles, quantités, adresse) ou sur {B('Annuler')}.</li>
<li>Après l'expédition, le transporteur, le numéro de suivi et la date prévue apparaissent dans le suivi.</li></ul>"""),
        ("Livraison et paiement", """
<ul><li>Livraison partout en Tunisie sous <b>24 à 72 h</b>.</li>
<li>Frais : <b>8 DT</b>, <b>gratuite dès 500 DT</b> d'articles.</li>
<li>Paiement <b>en espèces au livreur</b>, à la réception. Aucun paiement en ligne n'est demandé.</li>
<li>Tous les prix sont en dinars tunisiens (TND).</li></ul>"""),
        ("Programme de fidélité", f"""
<ul><li><b>1 DT dépensé = 1 point</b> sur les articles éligibles (hors livraison), crédités quand la commande est <b>livrée</b>.</li>
<li><b>50 points</b> offerts à l'inscription.</li>
<li>Dès <b>500 points</b> cumulés, convertis-les en réduction au moment de commander (par exemple 100 pts = 5 DT, 200 pts = 10 DT, 500 pts = 25 DT).</li>
<li>Une commande annulée te rend les points utilisés.</li></ul>
<div class="tip">Solde, carte fidélité et historique : <b>👤 → Ma fidélité</b>.</div>"""),
        ("Ton espace client", """
<ul><li><b>Mes commandes</b> : suivi, modification, annulation, avis.</li>
<li><b>Mes adresses</b> : ajoute, modifie ou supprime tes adresses et choisis celle par défaut.</li>
<li><b>Mes favoris</b> : tes produits ♥ (un produit retiré de la vente s'affiche « Plus disponible »).</li>
<li><b>Ma fidélité</b> : points, paliers et carte.</li></ul>"""),
        ("Donner ton avis", f"""
<p>Quand ta commande est livrée, la <b>cloche 🔔</b> et un e-mail t'invitent à la noter.</p>
<ol><li>Clique sur {B('Donner mon avis')} dans <b>Mes commandes</b>.</li>
<li>Choisis de <b>1 à 5 étoiles</b> et ajoute un commentaire (facultatif).</li>
<li>Clique sur {B('Envoyer')}. Ton avis est publié après validation par WMARKET.</li></ol>"""),
        ("Questions fréquentes", """
<ul><li><b>Je ne trouve pas ma commande ?</b> Connecte-toi avec le même compte que celui utilisé pour commander.</li>
<li><b>Je veux changer d'adresse après confirmation ?</b> Contacte-nous vite sur WhatsApp avec ton numéro de commande.</li>
<li><b>Un produit est épuisé ?</b> Ajoute-le à tes favoris et reviens plus tard.</li></ul>"""),
    ],
    foot=[("WhatsApp / Tél.", L("+216 26 500 936")), ("E-mail", L("wmarket.tn@gmail.com")),
          ("Réseaux", "Instagram · Facebook"), ("Site", L("wmarket.tn · Kelibia"))],
)

AR = dict(
    lang="ar", dir="rtl", title="WMARKET — الدليل السريع للحريف",
    cover=("الدليل السريع", "اطلب من wmarket.tn في بضع دقائق: الحساب، الطلب، المتابعة ونقاط الوفاء."),
    chips=["توصيل لكامل تراب الجمهورية · 24–72 ساعة", "8 د.ت · مجاني ابتداءً من 500 د.ت", "الدفع نقداً عند الاستلام"],
    sections=[
        ("إنشاء حسابك", f"""
<p>الحساب ضروري لإتمام الطلب، ويمكّنك أيضاً من متابعة طلباتك وجمع النقاط.</p>
<ol><li>ادخل إلى {L('<b>wmarket.tn</b>')} واضغط على أيقونة <b>👤</b> في أعلى الصفحة.</li>
<li>سجّل بـ<b>البريد الإلكتروني وكلمة السر</b> أو بضغطة واحدة عبر <b class="ltr">Google</b>.</li>
<li>تمّ! تحصل على <b>50 نقطة وفاء</b> هدية عند التسجيل.</li></ol>"""),
        ("البحث عن منتج", f"""
<ul><li><b>البحث</b>: اكتب كلمة في خانة {B('Rechercher...')} ثم اضغط Entrée.</li>
<li><b>الأصناف</b>: أحذية، إلكترونيك، موضة وإكسسوارات، جمال وعطور، رياضة وترفيه.</li>
<li><b>التصفية</b>: حسب الصنف الفرعي والترتيب (السعر، الجديد). وللأحذية: الحالة، المقاس والماركة.</li></ul>
<div class="tip">اضغط على <b>♥</b> لحفظ المنتج في <b class="ltr">Mes favoris</b> (المفضلة).</div>"""),
        ("الإضافة إلى السلة", f"""
<ol><li>افتح صفحة المنتج.</li>
<li>اختر <b>المقاس أو الخيار</b> (المقاسات النافدة تظهر باللون الرمادي) والكمية.</li>
<li>اضغط على {B('Ajouter au panier')}.</li>
<li>في السلة (أيقونة 🛒): غيّر الكمية بـ<b>− / +</b>، احذف منتجاً بـ🗑، ثم اضغط على {B('Commander')}.</li></ol>"""),
        ("إتمام الطلب", f"""
<ol><li>اختر عنواناً محفوظاً أو املأ: <b>الاسم الكامل، الهاتف، الولاية، المنطقة</b>، المعتمدية، المدينة، الترقيم البريدي (4 أرقام) و<b>العنوان المفصّل</b> (النهج، الرقم، الطابق…).</li>
<li>اختر «<i class="ltr">Enregistrer cette adresse</i>» لحفظ العنوان وعدم إعادة كتابته.</li>
<li>أضف ملاحظة للموزّع إن لزم الأمر، واستعمل نقاط الوفاء إن رغبت.</li>
<li>راجع الملخّص واضغط على {B('Confirmer · total')}.</li></ol>
<div class="tip">تحصل على <b>رقم الطلب</b>، ويتصل بك فريق WMARKET على الرقم المُدخل لتأكيده: أبقِ هاتفك قريباً منك.</div>"""),
        ("المتابعة، التعديل أو الإلغاء", f"""
<p>أيقونة <b>👤</b> ← <b class="ltr">Mes commandes</b> (طلباتي)، ثم {B('Suivi de la commande')}.</p>
<div class="steps"><span>في الانتظار</span><span>مؤكَّد</span><span>تمّ الشحن</span><span>تمّ التسليم</span><span class="c">ملغى</span></div>
<ul><li>ما دام الطلب <b>«في الانتظار» (<span class="ltr">En attente</span>)</b> يمكنك الضغط على {B('Modifier')} (المنتجات، الكميات، العنوان) أو على {B('Annuler')}.</li>
<li>بعد الشحن تظهر شركة النقل ورقم التتبّع وتاريخ التسليم المتوقّع.</li></ul>"""),
        ("التوصيل والدفع", """
<ul><li>توصيل إلى كامل ولايات الجمهورية في أجل <b>24 إلى 72 ساعة</b>.</li>
<li>المعلوم: <b>8 د.ت</b>، و<b>مجاني ابتداءً من 500 د.ت</b> من المشتريات.</li>
<li>الدفع <b>نقداً للموزّع</b> عند الاستلام، دون أي دفع عبر الإنترنت.</li>
<li>جميع الأسعار بالدينار التونسي (TND).</li></ul>"""),
        ("برنامج الوفاء", f"""
<ul><li><b>1 د.ت = 1 نقطة</b> على المنتجات المعنية (دون معلوم التوصيل)، تُضاف عند <b>تسليم</b> الطلب.</li>
<li><b>50 نقطة</b> هدية عند التسجيل.</li>
<li>ابتداءً من <b>500 نقطة</b> مجمّعة، حوّلها إلى تخفيض عند الطلب (مثلاً 100 نقطة = 5 د.ت، 200 نقطة = 10 د.ت، 500 نقطة = 25 د.ت).</li>
<li>عند إلغاء الطلب تُرجَع إليك النقاط المستعملة.</li></ul>
<div class="tip">الرصيد، بطاقة الوفاء والسجلّ: <b>👤 ← Ma fidélité</b>.</div>"""),
        ("فضاء الحريف", """
<ul><li><b class="ltr">Mes commandes</b>: متابعة الطلبات، تعديلها، إلغاؤها وتقييمها.</li>
<li><b class="ltr">Mes adresses</b>: إضافة عناوينك أو تعديلها أو حذفها واختيار العنوان الافتراضي.</li>
<li><b class="ltr">Mes favoris</b>: منتجاتك المفضّلة ♥ (المنتج الذي لم يعد متوفّراً يظهر «<span class="ltr">Plus disponible</span>»).</li>
<li><b class="ltr">Ma fidélité</b>: النقاط، المستويات والبطاقة.</li></ul>"""),
        ("تقييم طلبك", f"""
<p>عند تسليم الطلب، يدعوك <b>الجرس 🔔</b> ورسالة إلكترونية إلى تقييمه.</p>
<ol><li>اضغط على {B('Donner mon avis')} في <b class="ltr">Mes commandes</b>.</li>
<li>اختر من <b>1 إلى 5 نجوم</b> وأضف تعليقاً (اختياري).</li>
<li>اضغط على {B('Envoyer')}. يُنشر تقييمك بعد مراجعته من طرف WMARKET.</li></ol>"""),
        ("أسئلة متكرّرة", """
<ul><li><b>لا أجد طلبي؟</b> سجّل الدخول بنفس الحساب الذي استعملته عند الطلب.</li>
<li><b>أريد تغيير العنوان بعد التأكيد؟</b> اتصل بنا بسرعة عبر واتساب مع ذكر رقم الطلب.</li>
<li><b>المنتج نفد؟</b> أضفه إلى المفضّلة وعُد لاحقاً.</li></ul>"""),
    ],
    foot=[("واتساب / الهاتف", L("+216 26 500 936")), ("البريد الإلكتروني", L("wmarket.tn@gmail.com")),
          ("الشبكات", "Instagram · Facebook"), ("الموقع", L("wmarket.tn · Kelibia"))],
)

def render(d):
    cards = []
    # original order: compte, trouver, panier, commande, suivi, livraison, fidélité, espace, avis, FAQ
    order = [0, 1, 2, 5, 3, 4, 6, 8, 7, 9]
    for i, k in enumerate(order, 1):
        h, body = d["sections"][k]
        full = " full" if i in (5, 6) else ""
        cards.append(f'<div class="card{full}"><h2><span class="n">{i}</span>{h}</h2>{body}</div>')
    # first 5 cards on page 1, the rest on page 2
    page1, page2 = cards[:5], cards[5:]
    chips = "".join(f'<span class="chip{" o" if k else ""}">{c}</span>' for k, c in enumerate(d["chips"]))
    foot = "".join(f"<div><b>{k}</b>{v}</div>" for k, v in d["foot"])
    return f"""<!DOCTYPE html><html lang="{d['lang']}" dir="{d['dir']}"><head><meta charset="utf-8"><title>{d['title']}</title><style>{CSS}</style></head>
<body dir="{d['dir']}">
<div class="cover"><div class="brand"><img src="{LOGO}" alt=""><span class="ltr"><b>W</b>MARKET</span></div>
<h1>{d['cover'][0]}</h1><p>{d['cover'][1]}</p><div class="chips">{chips}</div></div>
<div class="grid">{''.join(page1)}</div>
<div class="grid pb">{''.join(page2)}</div>
<div class="foot">{foot}</div>
</body></html>"""

OUT.mkdir(parents=True, exist_ok=True)
for d, name in ((FR, "WMARKET-Guide-client-FR"), (AR, "WMARKET-Guide-client-AR")):
    html = HERE / f"{name}.html"
    html.write_text(render(d), encoding="utf-8")
    pdf = OUT / f"{name}.pdf"
    subprocess.run([EDGE, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files",
                    f"--print-to-pdf={pdf}", html.as_uri()], check=True, capture_output=True)
    print(pdf, pdf.stat().st_size)
