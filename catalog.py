"""
Şablonlar, video planları, almaz paketləri və qiymət qaydaları.
Bütün qiymət və paketləri birbaşa buradan dəyişə bilərsiniz.
"""

CATEGORIES = [
    {"id": "all", "label": "Hamısı"},
    {"id": "portrait", "label": "Portret"},
    {"id": "fashion", "label": "Moda"},
    {"id": "business", "label": "Biznes"},
    {"id": "creative", "label": "Kreativ"},
    {"id": "product", "label": "Məhsul"},
]

ASPECT_RATIOS = [
    {"id": "1:1", "label": "1:1", "sub": "Kvadrat"},
    {"id": "3:4", "label": "3:4", "sub": "Portret"},
    {"id": "9:16", "label": "9:16", "sub": "Story / Reels"},
    {"id": "16:9", "label": "16:9", "sub": "Geniş"},
]

QUALITY_OPTIONS = [
    {"id": "standard", "label": "Standart", "extra_gems": 0, "hint": "Sürətli generasiya"},
    {"id": "pro", "label": "Pro HD", "extra_gems": 4, "hint": "Daha detallı işləmə"},
]

TEMPLATES = [
    {
        "id": "studio_portrait",
        "title": "Kino Studiya Portreti",
        "subtitle": "Yumşaq işıqlı jurnal fotosessiyası",
        "category": "portrait",
        "gems_cost": 5,
        "badge": "TOP",
        "supports_photo": True,
        "photo_recommended": True,
        "default_ratio": "3:4",
        "palette": ["#2B1F1B", "#8B4F39", "#E9A97E"],
        "icon": "portrait",
        "prompt_prefix": (
            "Editorial fine-art studio portrait photography, dramatic softbox Rembrandt lighting, "
            "subtle warm film grain, shallow depth of field, luxury magazine aesthetic, "
            "natural skin texture, sharp focus on eyes. Preserve the subject's identity if a reference photo is provided."
        ),
        "placeholder": "Məsələn: qara sviter, isti qəhvəyi fon, sakit baxış...",
    },
    {
        "id": "business_avatar",
        "title": "Biznes Avatar",
        "subtitle": "LinkedIn və CV üçün peşəkar görünüş",
        "category": "business",
        "gems_cost": 6,
        "badge": "POPULYAR",
        "supports_photo": True,
        "photo_recommended": True,
        "default_ratio": "1:1",
        "palette": ["#162229", "#28536B", "#86BBD8"],
        "icon": "briefcase",
        "prompt_prefix": (
            "Ultra-clean executive corporate headshot photograph, tailored modern blazer, "
            "bright architectural office blurred background, balanced natural daylight, "
            "confident approachable expression, crisp camera quality. Preserve facial identity if a photo is uploaded."
        ),
        "placeholder": "Məsələn: tünd göy kostyum, ağ köynək, müasir ofis fonu...",
    },
    {
        "id": "baku_night",
        "title": "Gecə Bakı Atmosferi",
        "subtitle": "Yağışlı bulvar və neon şəhər işıqları",
        "category": "creative",
        "gems_cost": 5,
        "badge": "YENİ",
        "supports_photo": True,
        "photo_recommended": False,
        "default_ratio": "9:16",
        "palette": ["#121324", "#542E71", "#F28F3B"],
        "icon": "city",
        "prompt_prefix": (
            "Cinematic night street photography in Baku inspired by wet cobblestone boulevards, "
            "glowing warm amber and teal city reflections, futuristic architectural skyline in soft bokeh, "
            "atmospheric mist, 35mm anamorphic lens aesthetic. Integrate the person naturally if a photo is provided."
        ),
        "placeholder": "Məsələn: əlində qəhvə, qara plaş, arxada işıqlı qüllələr...",
    },
    {
        "id": "luxury_fashion",
        "title": "Moda Jurnalı Obrazı",
        "subtitle": "Yüksək moda və dəbli axşam üslubu",
        "category": "fashion",
        "gems_cost": 8,
        "badge": "PRO",
        "supports_photo": True,
        "photo_recommended": True,
        "default_ratio": "3:4",
        "palette": ["#1F1A1D", "#9B2C3F", "#F2C6B4"],
        "icon": "spark",
        "prompt_prefix": (
            "High-fashion editorial campaign photograph shot on medium format film, "
            "couture evening styling, sculptural studio shadows, warm champagne highlights, "
            "refined color grading, Vogue-level art direction. Keep the subject's likeness if a photo is uploaded."
        ),
        "placeholder": "Məsələn: mərmər zal, qızılı aksessuarlar, klassik axşam geyimi...",
    },
    {
        "id": "winter_story",
        "title": "Qış Nağılı Fotosessiyası",
        "subtitle": "Qarlı meşə, isti şərq işıqları və rahat üslub",
        "category": "fashion",
        "gems_cost": 6,
        "badge": "SEZON",
        "supports_photo": True,
        "photo_recommended": True,
        "default_ratio": "3:4",
        "palette": ["#1C2B33", "#4F7B8E", "#F5ECE3"],
        "icon": "snow",
        "prompt_prefix": (
            "Cozy cinematic winter photoshoot during soft snowfall at golden blue hour, "
            "warm glowing fairy lights bokeh, textured wool coat and scarf, crisp atmospheric air, "
            "high-end lifestyle photography. Preserve facial features if a reference image is attached."
        ),
        "placeholder": "Məsələn: krem rəngli palto, isti şokolad fincanı, yumşaq qar...",
    },
    {
        "id": "pixar_3d",
        "title": "3D Animasiya Karakteri",
        "subtitle": "Şirin 3D film personajına çevrilmə",
        "category": "creative",
        "gems_cost": 6,
        "badge": "TREND",
        "supports_photo": True,
        "photo_recommended": True,
        "default_ratio": "1:1",
        "palette": ["#1C2D42", "#2D82B7", "#F3A712"],
        "icon": "cube",
        "prompt_prefix": (
            "Charming stylized 3D animated feature film character portrait, expressive eyes, "
            "soft subsurface skin scattering, tactile fabric textures, global illumination studio render, "
            "rich cheerful colors, clean depth of field. Adapt the subject's likeness if a photo is provided."
        ),
        "placeholder": "Məsələn: gülümsəyən ifadə, pastel göy fon, səyahət çantası...",
    },
    {
        "id": "product_ad",
        "title": "Məhsul Reklam Çəkilişi",
        "subtitle": "Mağaza və Instagram üçün reklam vizuali",
        "category": "product",
        "gems_cost": 8,
        "badge": "BİZNES",
        "supports_photo": True,
        "photo_recommended": True,
        "default_ratio": "1:1",
        "palette": ["#1A2421", "#2E6F5E", "#DFC29A"],
        "icon": "camera",
        "prompt_prefix": (
            "Premium commercial product photography on sculptural travertine stone pedestal, "
            "soft directional sunlight with crisp natural leaf shadows, minimalist luxury branding aesthetic, "
            "crystal-clear sharp details. Feature the uploaded product faithfully if provided."
        ),
        "placeholder": "Məsələn: ətir şüşəsi, yaşıl mərmər səth, su damcıları...",
    },
    {
        "id": "anime_art",
        "title": "Anime Poster Üslubu",
        "subtitle": "İşıqlı illüstrasiya və kinematik fon",
        "category": "creative",
        "gems_cost": 5,
        "badge": "POP",
        "supports_photo": True,
        "photo_recommended": False,
        "default_ratio": "3:4",
        "palette": ["#24172E", "#B63D6E", "#FFBC7D"],
        "icon": "brush",
        "prompt_prefix": (
            "Masterpiece modern anime film illustration, luminous sunset sky clouds, "
            "crisp clean line art, painterly background scenery, emotional cinematic composition, "
            "high detail. Reimagine the uploaded subject in anime style if provided."
        ),
        "placeholder": "Məsələn: dəniz kənarı qatar stansiyası, gün batımı, küləkli saçlar...",
    },
    {
        "id": "custom_image",
        "title": "Sərbəst Prompt",
        "subtitle": "İstədiyiniz səhnəni öz sözlərinizlə yaradın",
        "category": "portrait",
        "gems_cost": 5,
        "badge": "AÇIQ",
        "supports_photo": True,
        "photo_recommended": False,
        "default_ratio": "1:1",
        "palette": ["#1B1A18", "#EA4C2B", "#F6C28B"],
        "icon": "wand",
        "prompt_prefix": (
            "High-resolution visually striking artwork matching the user's exact request, "
            "clean composition, rich natural lighting, sharp focus."
        ),
        "placeholder": "İstədiyiniz şəkli ətraflı təsvir edin...",
    },
]

VIDEO_ROADMAP = [
    {
        "id": "video_img2vid",
        "title": "Fotodan Video (Kling / Veo)",
        "subtitle": "Statik şəklinizi 5–10 saniyəlik canlı səhnəyə çevirin",
        "eta": "Tezliklə",
        "est_gems": 15,
        "palette": ["#1C1917", "#44403C", "#EA4C2B"],
    },
    {
        "id": "video_motion",
        "title": "Trend Hərəkət Köçürmə",
        "subtitle": "Referans videodakı hərəkəti öz şəklinizə tətbiq edin",
        "eta": "Tezliklə",
        "est_gems": 25,
        "palette": ["#142420", "#0D7A5F", "#86EFAC"],
    },
    {
        "id": "video_lipsync",
        "title": "Lip-Sync Danışan Avatar",
        "subtitle": "Səs və ya mətn əlavə edib danışan video hazırlayın",
        "eta": "Tezliklə",
        "est_gems": 20,
        "palette": ["#23192D", "#6D28D9", "#F5B041"],
    },
]

GEM_PACKS = [
    {
        "id": "start",
        "title": "Start Paket",
        "gems": 50,
        "bonus": 0,
        "stars_price": 25,
        "ton_price": 0.5,
        "tagline": "~10 standart şəkil",
        "popular": False,
    },
    {
        "id": "popular",
        "title": "Populyar Paket",
        "gems": 150,
        "bonus": 20,
        "stars_price": 65,
        "ton_price": 1.2,
        "tagline": "~34 standart şəkil",
        "popular": True,
    },
    {
        "id": "creator",
        "title": "Kreator Paket",
        "gems": 350,
        "bonus": 50,
        "stars_price": 140,
        "ton_price": 2.5,
        "tagline": "~80 standart şəkil",
        "popular": False,
    },
    {
        "id": "vip",
        "title": "VIP Paket",
        "gems": 800,
        "bonus": 150,
        "stars_price": 300,
        "ton_price": 5.0,
        "tagline": "~190 standart şəkil",
        "popular": False,
    },
]


def get_template(template_id: str) -> dict | None:
    for tpl in TEMPLATES:
        if tpl["id"] == template_id:
            return tpl
    return None


def get_pack(pack_id: str) -> dict | None:
    for pack in GEM_PACKS:
        if pack["id"] == pack_id:
            return pack
    return None


def get_quality(quality_id: str) -> dict:
    for q in QUALITY_OPTIONS:
        if q["id"] == quality_id:
            return q
    return QUALITY_OPTIONS[0]


def calculate_image_cost(template: dict, quality_id: str) -> int:
    q = get_quality(quality_id)
    return int(template["gems_cost"]) + int(q["extra_gems"])
