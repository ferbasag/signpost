"""The notes the user sees from signpost's hook, in every language signpost speaks.

Only text that reaches the user without Claude in between lives here: the line at chat start
and its notes. Everything Claude says (suggestions, questions, /signpost) comes in the user's
language anyway, so the rules for Claude stay in English.

English and German are written by hand. The other languages are machine translations: a
correction from a native speaker is welcome. Every language must have the same keys and the
same {placeholders} as English (tests/test_contract.py checks it).
"""

# Language codes as signpost accepts them in ~/.signpost/config.json, with their own names.
NAMES = {
    "en": "English",
    "cs": "Čeština",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "hu": "Magyar",
    "it": "Italiano",
    "ja": "日本語",
    "ko": "한국어",
    "nl": "Nederlands",
    "pl": "Polski",
    "pt-BR": "Português (Brasil)",
    "ru": "Русский",
    "tr": "Türkçe",
    "uk": "Українська",
    "zh-Hans": "简体中文",
    "zh-Hant": "繁體中文",
}

# on: after "🪧 signpost " at chat start. map_cut, skills_cut_*, new: notes after it, joined by " · ".
# broken: a Claude Code update broke a self-check (health.py), {version} and {checks}.
MESSAGES = {
    "en": {
        "on": "on · /signpost shows where things stand",
        "map_cut": "your map was cut to fit, shorten ~/.signpost/map.md",
        "skills_cut_map": "{n} typed skills did not fit, shorten ~/.signpost/map.md",
        "skills_cut_ignore": "{n} typed skills did not fit, add rarely used ones to ~/.signpost/ignore.txt",
        "new": "new: {names}{more}, not in your map yet (/signpost map)",
        "more": " and {n} more",
        "broken": "Claude Code {version} changed something signpost relies on ({checks}), so signpost may stay silent where it should help; for details type /signpost doctor",
    },
    "cs": {
        "on": "zapnuto · /signpost ukáže, jak věci stojí",
        "map_cut": "tvoje mapa byla zkrácena, aby se vešla; zkrať ~/.signpost/map.md",
        "skills_cut_map": "ručně zadávané skilly, které se nevešly: {n}; zkrať ~/.signpost/map.md",
        "skills_cut_ignore": "ručně zadávané skilly, které se nevešly: {n}; málo používané přidej do "
                             "~/.signpost/ignore.txt",
        "new": "nové: {names}{more}, zatím nejsou ve tvé mapě (/signpost map)",
        "more": " a {n} dalších",
        "broken": "Claude Code {version} změnil něco, na co signpost spoléhá ({checks}), takže signpost může mlčet tam, kde má pomoci; podrobnosti: napiš /signpost doctor",
    },
    "de": {
        "on": "an · /signpost zeigt, wo die Dinge stehen",
        "map_cut": "deine Karte wurde gekürzt, damit sie passt; kürze ~/.signpost/map.md",
        "skills_cut_map": "{n} getippte Skills passten nicht mehr hinein; kürze ~/.signpost/map.md",
        "skills_cut_ignore": "{n} getippte Skills passten nicht mehr hinein; trag selten genutzte in "
                             "~/.signpost/ignore.txt ein",
        "new": "neu: {names}{more}, noch nicht in deiner Karte (/signpost map)",
        "more": " und {n} weitere",
        "broken": "Claude Code {version} hat etwas geändert, worauf signpost baut ({checks}), signpost schweigt dann womöglich, wo es helfen soll; Einzelheiten: /signpost doctor tippen",
    },
    "es": {
        "on": "activado · /signpost muestra cómo van las cosas",
        "map_cut": "tu mapa se recortó para que cupiera; acorta ~/.signpost/map.md",
        "skills_cut_map": "{n} skills que se escriben a mano no cupieron; acorta ~/.signpost/map.md",
        "skills_cut_ignore": "{n} skills que se escriben a mano no cupieron; añade los poco usados a "
                             "~/.signpost/ignore.txt",
        "new": "nuevo: {names}{more}, aún no en tu mapa (/signpost map)",
        "more": " y {n} más",
        "broken": "Claude Code {version} cambió algo de lo que depende signpost ({checks}), así que signpost puede quedarse callado donde debería ayudar; para más detalles, escribe /signpost doctor",
    },
    "fr": {
        "on": "activé · /signpost montre où en sont les choses",
        "map_cut": "ta carte a été raccourcie pour tenir ; raccourcis ~/.signpost/map.md",
        "skills_cut_map": "{n} skills à saisir à la main n'ont pas tenu ; raccourcis ~/.signpost/map.md",
        "skills_cut_ignore": "{n} skills à saisir à la main n'ont pas tenu ; ajoute les moins utilisés à "
                             "~/.signpost/ignore.txt",
        "new": "nouveau : {names}{more}, pas encore dans ta carte (/signpost map)",
        "more": " et {n} autres",
        "broken": "Claude Code {version} a changé quelque chose dont signpost dépend ({checks}), signpost risque donc de se taire là où il devrait aider ; pour les détails, tape /signpost doctor",
    },
    "hu": {
        "on": "bekapcsolva · a /signpost megmutatja, hol tartanak a dolgok",
        "map_cut": "a térképed rövidítve lett, hogy beférjen; rövidítsd a ~/.signpost/map.md fájlt",
        "skills_cut_map": "{n} kézzel beírandó skill nem fért be; rövidítsd a ~/.signpost/map.md fájlt",
        "skills_cut_ignore": "{n} kézzel beírandó skill nem fért be; a ritkán használtakat írd a "
                             "~/.signpost/ignore.txt fájlba",
        "new": "új: {names}{more}, még nincs a térképeden (/signpost map)",
        "more": " és még {n}",
        "broken": "a Claude Code {version} megváltoztatott valamit, amire a signpost épít ({checks}), ezért a signpost hallgathat ott, ahol segítenie kellene; részletek: írd be: /signpost doctor",
    },
    "it": {
        "on": "attivo · /signpost mostra a che punto sono le cose",
        "map_cut": "la tua mappa è stata accorciata per starci; accorcia ~/.signpost/map.md",
        "skills_cut_map": "{n} skill da digitare a mano non ci stavano; accorcia ~/.signpost/map.md",
        "skills_cut_ignore": "{n} skill da digitare a mano non ci stavano; aggiungi quelle usate di rado a "
                             "~/.signpost/ignore.txt",
        "new": "nuove: {names}{more}, non ancora nella tua mappa (/signpost map)",
        "more": " e altre {n}",
        "broken": "Claude Code {version} ha cambiato qualcosa su cui signpost si basa ({checks}), quindi signpost potrebbe restare in silenzio dove dovrebbe aiutare; per i dettagli scrivi /signpost doctor",
    },
    "ja": {
        "on": "オン · /signpost で現在の状況を表示",
        "map_cut": "マップが長すぎたため一部を省略しました。~/.signpost/map.md を短くしてください",
        "skills_cut_map": "手入力するスキルのうち {n} 件が入りきりませんでした。~/.signpost/map.md を短くしてください",
        "skills_cut_ignore": "手入力するスキルのうち {n} 件が入りきりませんでした。あまり使わないものを "
                             "~/.signpost/ignore.txt に追加してください",
        "new": "新規: {names}{more}、まだマップにありません (/signpost map)",
        "more": " ほか {n} 件",
        "broken": "Claude Code {version} で signpost が頼りにしている部分が変わりました（{checks}）。signpost が本来手伝う場面で黙ってしまう可能性があります。詳しくは /signpost doctor と入力してください",
    },
    "ko": {
        "on": "켜짐 · /signpost로 현재 상황 보기",
        "map_cut": "맵이 너무 길어 일부가 잘렸습니다. ~/.signpost/map.md를 줄여 주세요",
        "skills_cut_map": "직접 입력하는 스킬 {n}개가 들어가지 못했습니다. ~/.signpost/map.md를 줄여 주세요",
        "skills_cut_ignore": "직접 입력하는 스킬 {n}개가 들어가지 못했습니다. 자주 쓰지 않는 것은 "
                             "~/.signpost/ignore.txt에 추가하세요",
        "new": "새 스킬: {names}{more}, 아직 맵에 없음 (/signpost map)",
        "more": " 외 {n}개",
        "broken": "Claude Code {version} 에서 signpost 가 의존하는 부분이 바뀌었습니다({checks}). signpost 가 도와야 할 때 조용할 수 있습니다. 자세한 내용은 /signpost doctor 를 입력하세요",
    },
    "nl": {
        "on": "aan · /signpost laat zien hoe het ervoor staat",
        "map_cut": "je kaart is ingekort om te passen; maak ~/.signpost/map.md korter",
        "skills_cut_map": "{n} zelf te typen skills pasten niet; maak ~/.signpost/map.md korter",
        "skills_cut_ignore": "{n} zelf te typen skills pasten niet; zet weinig gebruikte in ~/.signpost/ignore.txt",
        "new": "nieuw: {names}{more}, nog niet in je kaart (/signpost map)",
        "more": " en {n} meer",
        "broken": "Claude Code {version} heeft iets veranderd waar signpost op steunt ({checks}), dus signpost kan stil blijven waar het zou moeten helpen; typ /signpost doctor voor details",
    },
    "pl": {
        "on": "włączony · /signpost pokazuje, jak stoją sprawy",
        "map_cut": "twoja mapa została skrócona, żeby się zmieściła; skróć ~/.signpost/map.md",
        "skills_cut_map": "nie zmieściły się skille wpisywane ręcznie: {n}; skróć ~/.signpost/map.md",
        "skills_cut_ignore": "nie zmieściły się skille wpisywane ręcznie: {n}; rzadko używane dodaj do "
                             "~/.signpost/ignore.txt",
        "new": "nowe: {names}{more}, jeszcze nie ma ich w twojej mapie (/signpost map)",
        "more": " i {n} więcej",
        "broken": "Claude Code {version} zmienił coś, na czym opiera się signpost ({checks}), więc signpost może milczeć tam, gdzie powinien pomóc; szczegóły: wpisz /signpost doctor",
    },
    "pt-BR": {
        "on": "ativado · /signpost mostra como as coisas estão",
        "map_cut": "seu mapa foi encurtado para caber; encurte ~/.signpost/map.md",
        "skills_cut_map": "{n} skills digitadas à mão não couberam; encurte ~/.signpost/map.md",
        "skills_cut_ignore": "{n} skills digitadas à mão não couberam; adicione as pouco usadas a "
                             "~/.signpost/ignore.txt",
        "new": "novo: {names}{more}, ainda não está no seu mapa (/signpost map)",
        "more": " e mais {n}",
        "broken": "o Claude Code {version} mudou algo de que o signpost depende ({checks}), então o signpost pode ficar calado onde deveria ajudar; para detalhes, digite /signpost doctor",
    },
    "ru": {
        "on": "включён · /signpost показывает, как обстоят дела",
        "map_cut": "карта сокращена, чтобы поместиться; сократи ~/.signpost/map.md",
        "skills_cut_map": "не поместилось навыков, вводимых вручную: {n}; сократи ~/.signpost/map.md",
        "skills_cut_ignore": "не поместилось навыков, вводимых вручную: {n}; добавь редко используемые в "
                             "~/.signpost/ignore.txt",
        "new": "новое: {names}{more}, пока нет в твоей карте (/signpost map)",
        "more": " и ещё {n}",
        "broken": "Claude Code {version} изменил то, на что опирается signpost ({checks}), поэтому signpost может молчать там, где должен помогать; подробности: набери /signpost doctor",
    },
    "tr": {
        "on": "açık · /signpost işlerin ne durumda olduğunu gösterir",
        "map_cut": "haritan sığması için kısaltıldı; ~/.signpost/map.md dosyasını kısalt",
        "skills_cut_map": "elle yazılan {n} skill sığmadı; ~/.signpost/map.md dosyasını kısalt",
        "skills_cut_ignore": "elle yazılan {n} skill sığmadı; az kullanılanları ~/.signpost/ignore.txt dosyasına ekle",
        "new": "yeni: {names}{more}, henüz haritanda yok (/signpost map)",
        "more": " ve {n} tane daha",
        "broken": "Claude Code {version}, signpost'un dayandığı bir şeyi değiştirdi ({checks}), bu yüzden signpost yardım etmesi gereken yerde sessiz kalabilir; ayrıntılar için /signpost doctor yaz",
    },
    "uk": {
        "on": "увімкнено · /signpost показує, як ідуть справи",
        "map_cut": "карту скорочено, щоб вона вмістилася; скороти ~/.signpost/map.md",
        "skills_cut_map": "не вмістилося навичок, що вводяться вручну: {n}; скороти ~/.signpost/map.md",
        "skills_cut_ignore": "не вмістилося навичок, що вводяться вручну: {n}; додай рідко вживані до "
                             "~/.signpost/ignore.txt",
        "new": "нове: {names}{more}, ще немає у твоїй карті (/signpost map)",
        "more": " і ще {n}",
        "broken": "Claude Code {version} змінив те, на що спирається signpost ({checks}), тому signpost може мовчати там, де має допомагати; подробиці: набери /signpost doctor",
    },
    "zh-Hans": {
        "on": "已开启 · /signpost 显示当前进展",
        "map_cut": "你的地图过长，已被截断；请精简 ~/.signpost/map.md",
        "skills_cut_map": "有 {n} 个需手动输入的技能未能放入；请精简 ~/.signpost/map.md",
        "skills_cut_ignore": "有 {n} 个需手动输入的技能未能放入；请把不常用的加入 ~/.signpost/ignore.txt",
        "new": "新增：{names}{more}，尚未写入你的地图（/signpost map）",
        "more": " 等另外 {n} 个",
        "broken": "Claude Code {version} 改动了 signpost 依赖的内容（{checks}），signpost 可能在该帮忙时保持沉默；详情请输入 /signpost doctor",
    },
    "zh-Hant": {
        "on": "已開啟 · /signpost 顯示目前進展",
        "map_cut": "你的地圖過長，已被截斷；請精簡 ~/.signpost/map.md",
        "skills_cut_map": "有 {n} 個需手動輸入的技能未能放入；請精簡 ~/.signpost/map.md",
        "skills_cut_ignore": "有 {n} 個需手動輸入的技能未能放入；請把不常用的加入 ~/.signpost/ignore.txt",
        "new": "新增：{names}{more}，尚未寫入你的地圖（/signpost map）",
        "more": " 等另外 {n} 個",
        "broken": "Claude Code {version} 改動了 signpost 依賴的內容（{checks}），signpost 可能在該幫忙時保持沉默；詳情請輸入 /signpost doctor",
    },
}

# One-word replies (yes, no, thanks, go on) that get no line, in every language at once:
# the user may write in another language than the system speaks.
TRIVIAL = {
    "ok", "okay", "yes", "no", "thanks", "thx", "go", "y", "n",            # en
    "ano", "ne", "díky", "děkuji", "pokračuj", "jo",                        # cs
    "ja", "nein", "danke", "weiter",                                        # de
    "sí", "si", "gracias", "sigue", "vale",                                 # es
    "oui", "non", "merci", "continue", "d'accord",                          # fr
    "igen", "nem", "köszi", "köszönöm", "tovább", "oké",                    # hu
    "sì", "grazie", "continua",                                             # it
    "はい", "いいえ", "ありがとう", "続けて", "うん",                         # ja
    "네", "예", "아니요", "감사합니다", "고마워", "계속",                      # ko
    "nee", "bedankt", "ga door",                                            # nl
    "tak", "nie", "dzięki", "dziękuję", "dalej",                            # pl
    "sim", "não", "obrigado", "obrigada", "valeu",                          # pt
    "да", "нет", "спасибо", "дальше", "продолжай", "ок",                    # ru
    "evet", "hayır", "hayir", "teşekkürler", "sağol", "sağ ol", "devam", "tamam",    # tr
    "так", "ні", "дякую", "далі", "продовжуй",                              # uk
    "好", "是", "不", "好的", "谢谢", "謝謝", "继续", "繼續",                  # zh
}

def normalise(value):
    """A language code signpost speaks, or "": de_DE.UTF-8 -> de, zh_TW -> zh-Hant, pt_PT -> pt-BR.

    Reads locale names and BCP 47 tags alike: for Chinese the script subtag decides (Hans, Hant),
    else the region (TW, HK, MO mean traditional), else simplified."""
    if not isinstance(value, str):
        return ""
    v = value.split(".")[0].split("@")[0].strip().replace("_", "-").lower()
    if v in ("", "c", "posix"):
        return ""
    parts = v.split("-")
    if parts[0] == "zh":
        if "hans" in parts[1:]:
            return "zh-Hans"
        return "zh-Hant" if any(p in ("hant", "tw", "hk", "mo") for p in parts[1:]) else "zh-Hans"
    if parts[0] == "pt":
        return "pt-BR"
    return parts[0] if parts[0] in MESSAGES else ""
