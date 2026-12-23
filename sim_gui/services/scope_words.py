"""The words of a program's page that say what may be tested, for scope_import.py and scope_tables.py: in the fifteen
languages of the app, as platforms and people write them."""
from __future__ import annotations

import re

GAP = r"[\s_-]+"
OUT = re.compile(
    rf"out{GAP}of{GAP}(?:the{GAP})?scope|outside{GAP}(?:of{GAP})?(?:the{GAP})?scope|off{GAP}limits|(?:\bnot|\bnever|n't|\bno{GAP}longer){GAP}(?:[^\s_-]+{GAP}){{0,6}}?in{GAP}(?:the{GAP})?scope"
    rf"|\b(?:ineligible|exempt|forbidden|prohibited)|!exclude|\bnot{GAP}(?:eligible|allowed|permitted|authori[sz]ed)|\bexclu(?:ded?s?|sions?)\b"
    rf"|(?:\bdo{GAP}not|\bdon't|\bnever|\bmust{GAP}not|\bmay{GAP}not|\bshould{GAP}not|\bcannot){GAP}(?:be{GAP})?(?:test|touch|attack|scan|target)|\bthird{GAP}part(?:y|ies)\b"
    r"|вне\s+(?:области|скоупа|рамок|программы|зоны)|за\s+(?:рамками|пределами)|не\s+в\s+(?:скоупе|области)|исключ[её]н(?!ием)|не\s+(?:входит|входят|тестировать|трогать|проверять|тестируйте|трогайте)|запрещ|нельзя|недопустим"
    r"|поза\s+(?:межами|областю|скоупом)|винят(?!ком)|виключен(?!ням)|не\s+(?:входить|входять|чіпати|тестувати|перевіряти)|заборон|не\s+можна"
    r"|außerhalb|ausserhalb|ausgeschlossen|ausschl[uü]ss|ausnahmen|nicht\s+(?:im\s+(?:scope|umfang)|erlaubt|testen|gestattet)|verboten"
    r"|hors\s+(?:du\s+|de\s+)?(?:la\s+)?(?:périmètre|perimetre|scope|champ|portée)|(?<!l')\bexclus|interdit|ne\s+pas\s+tester|non\s+autoris"
    r"|fuera\s+de(?:l)?\s+alcance|excluid|exclusiones|prohibid|no\s+(?:probar|permitid|autorizad)|fora\s+d[oe]\s+(?:escopo|âmbito)|exclusões|exclu[ií]d|proibid|não\s+(?:testar|permitid|autorizad)"
    r"|poza\s+zakresem|wykluczon|wykluczeni|wyłączon|zabronion|zakazan|nie\s+(?:testować|wolno)|ngoài\s+phạm\s+vi|loại\s+trừ|không\s+(?:kiểm\s+thử|được\s+phép|trong\s+phạm\s+vi)"
    r"|范围外|范围之外|不在.{0,8}范围|排除|禁止|不允许|请勿|不要测试|범위\s*(?:외|밖)|제외|금지|خارج\s+النطاق|مستثن|ممنوع|محظور|दायरे\s+से\s+बाहर|वर्जित|আওতার\s+বাইরে|পরিধির\s+বাইরে|নিষিদ্ধ|دائرہ\s+کار\s+سے\s+باہر", re.I)
# Only a heading as plain as this says that what follows is in scope again: "not mentioned to be in scope" is none.
THINGS = rf"(?:targets?|assets?|domains?|sub{GAP}?domains?|hosts?|systems?|items?|websites?|urls?|scope|ips?|ranges?|networks?|apis?|applications?|services?|of|and|&|the|all|following|our|only|are|is|list|also)"
IN = re.compile(
    rf"(?:{THINGS}{GAP})*in{GAP}(?:the{GAP})?scope(?:{GAP}{THINGS})*|в\s+(?:области|скоупе|рамках|зоне)(?:\s+программы)?|в\s+(?:межах|скоупі)(?:\s+програми)?|im\s+(?:scope|umfang)"
    r"|(?:dans\s+le\s+)?périmètre|(?:dentro\s+del?|en(?:\s+el)?)\s+alcance|(?:dentro\s+do|em|no)\s+escopo|w\s+zakresie|trong\s+phạm\s+vi|(?:在)?(?:测试)?范围内|범위\s*(?:내|안)|ضمن\s+النطاق|داخل\s+النطاق|दायरे\s+में|আওতায়|دائرہ\s+کار\s+میں", re.I)
PURE_OUT = re.compile(rf"(?:{THINGS}{GAP})*(?:(?:out|outside){GAP}(?:of{GAP})?(?:the{GAP})?scope|not{GAP}in{GAP}(?:the{GAP})?scope)(?:{GAP}{THINGS})*", re.I)
EXCEPT = re.compile(
    rf"\bexcept(?:ing|ions?)?\b|\bexcluding\b|\bbut{GAP}not\b|\bother{GAP}than\b|\bapart{GAP}from\b|\bsave{GAP}for\b|\bminus\b|\bwithout\b|\bexclusive{GAP}of\b"
    r"|\bкроме\b|\bисключая\b|за\s+исключением|\bбез\b|\bпомимо\b|\bокрім\b|\bкрім\b|за\s+(?:винятком|виключенням)|\bвиключаючи\b|\bau(?:ß|ss)er\b|\bausgenommen\b|mit\s+ausnahme|\bohne\b|\bsauf\b|\bexcepté\b|à\s+l'(?:exception|exclusion)|\bexcluant\b|\bhormis\b|\bsans\b|\bhors\b"
    r"|\bexcepto\b|\bsalvo\b|\bmenos\b|\bsin\b|a\s+excepción|\bexcluyendo\b|\bexceto\b|\bsem\b|com\s+exceção|\bexcluindo\b|\boprócz\b|\bprócz\b|z\s+(?:wyjątkiem|wyłączeniem)|\bpoza\b|\bbez\b|wyłączając|\btrừ\b"
    r"|không\s+bao\s+gồm|(?<![排删移])除|不包括|不含|제외|빼고|باستثناء|عدا|إلا"
    r"|को\s+छोड़कर|के\s+अलावा|सिवाय|ছাড়া|বাদে|کے\s+علاوہ|سوائے|کو\s+چھوڑ\s+کر", re.I)
ALSO = re.compile(r"\bincl(?:uding|udes?|\.)?(?!\w)|\bsuch\s+as\b|\be\.?\s?g\b|\blike\b|for\s+example|\balso\b|\bаkа\b|\bвключая\b|\bнапример\b|в\s+том\s+числе|такие\s+как|\bвключно\b|\bнаприклад\b|\binklusive\b|\bz\.?\s?b\b|zum\s+beispiel"
                  r"|\by\s+compris\b|par\s+exemple|\bincluid|por\s+ejemplo|\bincluind|por\s+exemplo|\bw\s+tym\b|\bnp\b|bao\s+gồm|ví\s+dụ|包括|例如|포함|예를\s+들어|بما\s+في\s+ذلك|مثل", re.I)

# Yes and no --------------------------------------------------------------------------------------------------------------
YES = frozenset("true yes y 1 t wahr ja vrai oui verdadero sí si verdadeiro sim prawda tak истина да істина так true() 真 是 참 예 네 맞음 صحيح نعم हाँ हां सही হ্যাঁ হাঁ সত্য ہاں جی درست có đúng так".split())
NO = frozenset("""false no falsch nein faux non falso não nie fałsz нет ложь ні хибність không sai 否 不 假 没有 아니오 아니요 거짓 لا خطأ नहीं গলত না نہیں غلط
inactive disabled closed archived ✗ ✘ ❌ ✖ 🚫 ⛔ × [ ]""".replace("[ ]", "[]").split())
# Said under a heading of their own these are as clear: in, out, a cross in the box.
ALSO_YES = frozenset("in included active enabled open live allowed permitted ✅ ✓ ✔ ☑ ● x [x] (x) +".split())
ALSO_NO = frozenset("out n f 0 no() false()".split())
NOTHING_SAID = frozenset(("", "-", "–", "—", "?", "??", "…", "...", "n/a", "na", "tbd", "none", "unknown", "maybe", "partial", "partially", "null"))
# What a column is about: the scope; or something else, whose "no" says nothing of it.
SCOPED = re.compile(r"\bscope\b|_scope\b|\beligib|\ballowed\b|\bpermitted\b|\bauthori[sz]ed\b|\btestable\b|\btest(?:ing|ed)?\b|\bsubmission|\bstatus\b|\bstate\b|\bactive\b|\bincluded?\b"
                    r"|област|скоуп|входит|разреш|\bможно\b|статус|дозвол|\bмежах\b|можна|erlaubt|umfang|zulässig|autoris|périmètre|permitid|alcance|escopo|autorizad|zakres|dozwolon"
                    r"|范围|允许|状态|범위|허용|상태|النطاق|مسموح|दायरे|अनुमति|আওতা|অনুমতি|دائرہ|اجازت|phạm\s+vi|được\s+phép|trạng\s+thái", re.I)
ASIDE = re.compile(r"bount|reward|\bpaid\b|payout|\bprize|\bprice|\$|награ|выплат|вознагр|винагор|prämie|belohn|récomp|\bprimes?\b|recomp|\bpagos?\b|nagrod|wypłat|奖|赏|보상|포상|مكافأ|इनाम|পুরস্কার|انعام|thưởng"
                   r"|automat|scann|brute|\bd?dos\b|\blog.?in|\bauth(?!ori)|account|credential|password|вход|аккаунт|учёт|\bpii\b|personal|critical|severity|priorit|\btier\b|\bwaf\b|\bcdn\b|production|\bprod\b"
                   r"|mobile|\bssl\b|\btls\b|\bhttps?\b|ipv6|\bpublic\b|\binternal\b|\bexternal\b|\bnew\b|\bproxy\b|\bvpn\b", re.I)
# It is there no longer, or not now: what is said so of an address keeps it from being a target.
GONE = re.compile(r"\bretired\b|\bdecommission|\bdeprecated\b|\bdiscontinued\b|\bsunset(?:ted)?\b|\bpaused\b|\bsuspended\b|\bon\s+hold\b|\bno\s+longer\b|\bremoved\s+(?:from|in|on|since|as\s+of)\b|\bleave\s+(?:\S+\s+){0,2}?alone\b"
                  r"|\bshut\s+down\b|\btaken\s+down\b|\bудал[её]н(?:а|о|ы)?\b|\bприостановлен|\bотключ[её]н(?:а|о|ы)?\b|\bвыведен\w*\s+из|\bснят\w*\s+с\b|\bбольше\s+не\b|\bвидален(?:о|а|ий|і)?\b|\bпризупинен|\bвимкнен|\bбільше\s+не\b"
                  r"|\babgeschaltet\b|\beingestellt\b|\bpausiert\b|\bstillgelegt\b|\bentfernt\b|\bnicht\s+mehr\b|\bretirée?s?\b|\bsupprimée?s?\b|\bsuspendue?s?\b|\ben\s+pause\b|\bn'est\s+plus\b"
                  r"|\bretirad[oa]s?\b|\beliminad[oa]s?\b|\bsuspendid[oa]s?\b|\ben\s+pausa\b|\bya\s+no\b|\bremovid[oa]s?\b|\bdesativad[oa]s?\b|\bsuspens[oa]s?\b|\bjá\s+não\b|\busunięt|\bwycofan|\bwstrzyman|\bjuż\s+nie\b"
                  r"|đã\s+(?:gỡ|xóa|ngừng)|tạm\s+dừng|không\s+còn|已(?:移除|下线|停用|关闭|暂停|废弃)|不再|제거됨|중단|종료됨|폐기|더\s+이상|أزيل|متوقف|موقوف|لم\s+يعد|हटा\s+दिया|अब\s+नहीं|সরানো\s+হয়েছে|আর\s+নেই|ہٹا\s+دیا|اب\s+نہیں", re.I)
# In scope, but nothing may be changed there: a line of the program cannot say it.
READING = re.compile(r"\bread[\s-]*only\b|\bdo\s+not\s+(?:write|modify|change)\b|\bnon[\s-]*destructive\b|только\s+(?:для\s+)?чтени|лише\s+(?:для\s+)?читанн|тільки\s+(?:для\s+)?читанн|\bnur\s+(?:lesen|lesend)|\blecture\s+seule\b|\bsolo\s+lectura\b"
                     r"|\b(?:somente|apenas|só)\s+leitura\b|\btylko\s+(?:do\s+)?odczyt|chỉ\s+đọc|只读|읽기\s*(?:전용|만)|للقراءة\s+فقط|केवल\s+पढ़|শুধু\s+পড়|صرف\s+پڑھ", re.I)
# A heading over addresses that are there to be read, not to be tested.
ELSEWHERE = re.compile(r"(?:known|open|accepted)\s+issues?|won'?t\s+fix|(?:(?:useful|related|important|other|external)\s+)?links?|references?|resources?|further\s+reading|contacts?(?:\s+(?:us|details|information))?|how\s+to\s+(?:contact|report).{0,40}"
                       r"|safe\s+harbou?r|(?:responsible\s+)?disclosure(?:\s+(?:policy|guidelines))?|(?:privacy|legal|security)\s+policy|hall\s+of\s+fame|acknowledge?ments?|faq|test\s+(?:accounts?|cards?|credentials)"
                       r"|(?:полезные\s+|важные\s+)?ссылки|контакты?|известные\s+(?:проблемы|уязвимости)|источники|документация|(?:корисні\s+)?посилання|контакти|відомі\s+проблеми|(?:nützliche\s+)?links|kontakt|bekannte\s+probleme"
                       r"|liens(?:\s+utiles)?|links\s+utiles|ressources|problèmes\s+connus|enlaces(?:\s+útiles)?|contacto|recursos|problemas\s+conocidos|links?\s+úteis|contato|problemas\s+conhecidos|(?:przydatne\s+)?linki|znane\s+problemy"
                       r"|liên\s+(?:kết|hệ)|已知问题|相关链接|参考资料|联系(?:我们|方式)|알려진\s+문제|참고\s*(?:자료|링크)|문의|روابط(?:\s+مفيدة)?|اتصل\s+بنا|संपर्क|उपयोगी\s+लिंक|যোগাযোগ|رابطہ", re.I)
