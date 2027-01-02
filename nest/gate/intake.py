"""書き込みの案の入口（N-12〜N-16。ADR-001 D6、約束 4）。DB を使わない。AI を使わない点検。

Claude が語り・書面・自分の面談記録から作った「書き込みの案」（JSON）を原文と突き合わせて点検し、
通ればゲートへの依頼を作る。手本：tsunagu-net の tsunagu/gate/intake.py（読むだけ）。

案の形：
  {"documentKind": "ProvisionDocument" | "OwnCaseRecord",
   "providerName": "…"（情報提供の書面のときだけ。原文に書かれた提供元の名前。機関 ID は書かない。N-24）,
   "clientId": "CLI-…"（既にいる本人。職員が選ぶ）,
   "receivedOn": "YYYY-MM-DD"（書面を受けた日。任意）,
   "newPeople": [{"ref", "familyName"?, "givenName"?, "familyNameKana"?, "givenNameKana"?}]（任意）,
   "facts": [{"quote", "text"?, "recordKind", "certainty", "providerCertainty"?, "informantKind",
              "aboutDate"?, "heardOn"?, "toldBy"?}],
   "involvements": [...]（任意。下の N-24a）,
   "ngActions": [{"quote", "action", "riskLevel", "reason"?}]（任意。禁忌の候補。G-63）,
   "carePreferences": [{"quote", "category", "instruction"}]（任意。推奨ケアの候補。G-63。優先度は書かせない。台帳 G-129）,
   "supportLog": {"quote", "date", "contactKind"?, "situation", "action"?, "nextAction"?, "note"?}（任意。面接記録。正典 v0.13）,
   "certificates": [{"quote", "type", "grade"?, "issuedDate"?, "nextRenewalDate"?}]（任意。手帳・受給者証。計画 L-イ）,
   "conditions": [{"quote", "name", "diagnosisDate"?}]（任意。診断）,
   "wishes": [{"quote", "content"}]（任意。本人の希望）,
   "careRoles": [{"quote", "name", "frequency"?, "note"?, "performedBy"?}]（任意。親などが担っている役割）,
   "publicAssistances": [{"quote", "type", "startDate"?, "endDate"?}]（任意。年金・手当）,
   "lifeHistories": [{"quote", "episode", "era"?}]（任意。生活歴）,
   "changes": [{"kind": "Expire", "targetId": "NGA-…" | "CPF-…", "validTo": "YYYY-MM-DD", "quote", "evidenceRecordId"?}]
              （任意。失効の案。正典 v0.16。自分の記録だけ）}

点検：
- quote は原文にそのまま有ること（空白・改行の違いだけは無視する）（N-12）
- 原本の指紋（documentHash）は、ここで原文から作る。案に書かせない（N-12）
- text を書くなら、quote に無い数字（日付・回数・金額・年齢・体重など）を含まないこと。全角の数字は半角と同じに数える。
  数字を足さない言い換えは警告して通す。text を書かなければ quote をそのまま本文にする（N-13）
- 確度は原文の印で決める：quote の直後（同じ行）の【…】。推測＞伝聞・未確認＞本人の話＞確認済み の順で弱いほうを採る。
  印が無ければ Unspecified。知らない印は推測で読み替えずに止める。自分の記録では certainty がこれと同じこと。
  書面では providerCertainty がこれと同じで、certainty が受けた側の確度（receiver_certainty）と同じこと。上げも下げも止める（N-14）
- 人は、既にいる人の ID（PER-…）か、案の中の新しい人の名札（英小文字で始め、英字・数字・ハイフンだけ。重複の無いもの。点検が使う名札は除く）か、本人（client）だけで指す。
  名前で既にいる人に結び付けない。新しい人は AiExtracted（Pending）で作る（D8。N-16）
- 提供元の機関は、案に機関 ID を書かせない（名前の一致だけで orgId を入れない）。原文の名前（providerName）から
  org_candidates.by_name で候補を出し、職員が選んだ機関 ID を provider_org_id で渡す。渡すまでは未確定で、依頼を作らない（N-24。D3）
- 機関の名前が無い言及（「区役所の窓口で」）は involvements [{"quote", "kind", "orgId"?, "concerns"?}] に書く（N-24a）。quote は事実の引用のどれか
  （その記録を根拠に結ぶ）。orgId は担当機関の推定（org_estimate.estimate。estimate で渡す）の候補の中からだけ。無ければ機関未確定。
  確度は書かせず、機関の名前の無い関わりはいつも Inference・終わり方 Unknown・AI 由来（Pending）。
  orgName のある関わりは、根拠の記録（同じ引用の事実）の確度を写す（SEMANTICS SEM-REC-05。2026-11-11 河原さん）。
  終わり方（howEnded）は orgName のある関わりにだけ、Ongoing だけを書ける。終わった値は止める（2026-11-12 河原さん）。候補から選んだら、推定の根拠（inferenceBasis）を推定の結果から付ける（案には書かせない）。後見は推定で作らない。推定の注記は結果の notes に載せる
- 任意後見（効力前。2026-12-30 河原さん。台帳 G-129）：kind Guardianship の関わりは、guardianshipType VoluntaryGuardianshipContracted だけを書ける。
  引用に、任意後見の契約をしたことと、まだ効力が無いことがはっきり書かれているときだけ通す。効力の有無が読めない・効力が生じている・
  ほかの類型は止める（事実の記録としては入る）。契約が今は無い（解除・取消しなど）、続柄の語があるのに concerns が無い（誰の契約かを職員に聞く）、
  原文のほかの所に効力発生・監督人の選任・解除がある、根拠が推測の記録だけ、も止める。通った案にも「原文で確かめる」注意を出す（台帳 G-130）。受任者は推定しない：orgId（住所からの推定）は書けない。引用に機関の名前があれば orgName に写し、
  職員が候補から選ぶ。名前が無ければ機関にも人にも結ばない。確度は根拠の記録の確度を写す（推定ではないので Inference にしない）
- 禁忌・推奨ケアの候補（G-63。正典 v0.9）：quote は案の事実の引用のどれかで、その記録を根拠に結ぶ（EVIDENCED_BY）。
  根拠が同じ案の中に無い候補は作らない。確度は書かせない（根拠の記録の確度を引き継ぐ。§6）。本文に引用に無い数字を足さない。
  いつも AI 由来（Pending）。本人から MUST_AVOID・REQUIRES で結ぶ
- 事実の recordKind・informantKind は必須で、正典の列挙値のどれか。見立て（certainty Inference）で informantKind が無ければ、
  もとになった情報源を書くよう理由を出して止める（確認点 L-0 の決めごと 6・9。SEMANTICS SEM-REC-04）
- 自分の記録の見立ての記録の種類は、話し手に合わせる（Self・Family・Neighbor なら Interview、Agency なら Observation、
  DocumentOnly なら Document）。合わなければ正しい組み合わせを出して止める（2026-11-12 河原さん。台帳 G-100・G-101）
- 根拠が見立て（Inference）の記録だけの候補は、禁忌は止め、推奨ケアは注意を出して通す（決めごと 8）
- 新しい人（newPeople）に任意の relation（本人との続柄 {kind, quote}）。値は親族の 8 つと PrimaryDoctor・Neighbor だけ。
  引用は案の事実のどれかで、原文の続柄の語を長い語から当てて確かめる。確度は根拠の事実から写す（2026-11-12 河原さん。SEM-REC-06。台帳 G-102）
- 新しい人（newPeople）は、どれかの事実の toldBy か関わりの concerns に使う。使われない人は止める（決めごと 10。N-46 #10 の注意から変えた）
- 面接記録（supportLog。決めごと 1〜5）：面接 1 回に 0 か 1 件。quote は案の事実の引用のどれか（その記録を根拠に結ぶ）。date は実在する日、
  situation は必須、contactKind は書くなら正典の列挙値。effectiveness は書かせない（判定は職員）。本文に原文全体に無い数字を足さない。
  AI 由来（Pending）で、本人に ABOUT、職員に AUTHORED_BY、根拠の記録に EVIDENCED_BY で結ぶ
- 新規の欄（計画 L-イ。2026-12-30 河原さん。台帳 G-124・G-127）：手帳・診断・希望・親の役割・年金・生活歴。どれも quote は案の事実の引用のどれかで、
  その記録を根拠に結ぶ（EVIDENCED_BY）。確度は書かせない。本文に引用に無い数字を足さない。いつも AI 由来（Pending）。
  親の役割の優先度（判断を含む）は書かせない。担う人（performedBy）は、既にいる人の ID か newPeople の ref
- 日付（新規の欄と、名前のある関わりの endDate）：YYYY-MM-DD の実在する日で、その年月日が引用にひと続きで、原文の一行の中に書かれていること。
  「年・月」で書かれた日付は「日」まであるときだけ読む。和暦（令和・平成・昭和。元年を含む）は点検が西暦に換算して確かめ、換算したことを注意に出す。
  元号の期間に合わない日付は止める。R9.3.31 などの略記は読まない（2026-12-30 河原さん。台帳 G-128）。
  年月までの日付は止め、日を職員に聞くよう理由に出す（補わない。G-124 (3)）。例外は一つ：値が YYYY-MM で、引用に同じ年月の
  「○年○月末まで」「○年○月末日」があるときだけ、点検が月の末日に換算し、換算したことを注意（warnings）と関わりの note に残す。
  「ごろ」が付くもの、年が引用に無いもの、月だけのものは換算しない（G-127 (4)）。Claude が自分で末日を書いたら、引用に無い数字として止まる
- 失効の案（changes。2027-01-01 河原さん。台帳 G-167。SEM-EXP-01）：今ある禁忌・推奨ケアに終わりの日（validTo）を書く案。変更の案
  （ChangeProposal。AI 由来・Pending）になり、本人に ABOUT、対象に TARGETS、根拠の記録に EVIDENCED_BY で結ぶ。対象はここでは変えない。
  (ア) evidenceRecordId が無ければ、quote は同じ案の事実の引用のどれか（その新しい記録を根拠にする）。
  (イ) evidenceRecordId があれば、既にある有効な記録を根拠にする。quote がその記録の引用の中にあるかは、DB を読む受付（proposal.submit）が確かめる。
  (イ) だけの案は、事実（facts）も原文も無くてよい（原文は出し直させない）。
  終わりの日は、根拠の引用に「日」まで書かれた日付（和暦・月末の換算は上の日付の決まりと同じ）か、根拠の事実の heardOn・aboutDate と同じ日だけ。
  合わなければ止め、職員の補足メモを原文にして出し直すよう理由に出す。根拠が見立て（Inference）だけなら、禁忌は止め、推奨ケアは注意で通す。
  同じ対象は一つの案に一度だけ。kind は Expire だけ（取り消しは v0.17、交代は v0.18）
- 案に、上の形に無い項目があれば止める。snake_case などの別の綴りも直さない（N-15）。ゲートの検証（validate.py）も同じ考え方
"""
import calendar
import copy
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from nest import canon, ids, semantics

DOC_KINDS = ("ProvisionDocument", "OwnCaseRecord")
# 見立て（確度 Inference）の記録の種類は、もとになった情報に合わせる（SEMANTICS SEM-REC-04。台帳 G-100・G-101）。
# 自分の記録だけ。情報提供の書面の見立ては決めていない
VIEW_RECORD_KIND = {"Self": "Interview", "Family": "Interview", "Neighbor": "Interview",
                    "Agency": "Observation", "DocumentOnly": "Document"}
TOP_KEYS = {"documentKind", "providerName", "clientId", "receivedOn", "newPeople", "facts", "involvements",
            "ngActions", "carePreferences", "supportLog",
            "certificates", "conditions", "wishes", "careRoles", "publicAssistances", "lifeHistories", "changes", "relations"}
# 失効の案（正典 v0.16。台帳 G-167）
CHANGE_KEYS = {"kind", "targetId", "validTo", "quote", "evidenceRecordId"}
CHANGE_TARGET_BY_PREFIX = {"NGA": "NgAction", "CPF": "CarePreference"}
# 取り消しの案（正典 v0.17。台帳 G-170。SEM-WDR-01）。入れてよい欄は kind と targetId だけ。理由は案に書かせない
WITHDRAW_KEYS = {"kind", "targetId"}
WITHDRAW_TARGET_BY_PREFIX = {"NGA": "NgAction", "CPF": "CarePreference", "REC": "Record", "CHP": "ChangeProposal"}
CHANGE_KINDS = ("Expire", "Withdraw", "Handover")
# 交代の案（正典 v0.18。2027-01-02 河原さん 10:47。台帳 G-183。SEMANTICS SEM-HND-01）。案に書けるのは、職員が原文に足した補足メモの
# 決まった一行だけ。前の人は、受付が順位で読む（案に人の ID・名前を書かない）。次の人は、新しい人（successor に名札）か、職員が窓で選ぶ
HANDOVER_KEYS = {"kind", "quote", "successor"}
HANDOVER_HELD_KEYS = {"kind", "evidenceRecordId", "successor"}   # 承認済みの補足メモの記録を根拠に出し直す形（台帳 G-184）
HANDOVER_HELD_MEMO = "根拠の記録 %s は、交代の補足メモの一行だけの記録でない（記録の引用の全体が、その一行であること）"
HANDOVER_ALONG = {"documentKind", "clientId", "facts", "newPeople", "changes"}
HANDOVER_FORM = "キーパーソンの交代：〈前の人〉から〈次の人〉へ（順位 n、YYYY年M月D日から）"
END_FORM = "キーパーソンの終わり：〈前の人〉（順位 n、YYYY年M月D日まで）"
HANDOVER_HEADS = ("キーパーソンの交代", "キーパーソンの終わり")
_SEP = r"[、,，。.．・]"
HANDOVER_LINE = re.compile(r"^キーパーソンの交代[：:](?P<prev>[^（）()]+?)から(?P<next>[^（）()]+?)へ[（(]順位(?P<rank>[0-9０-９]+)"
                           + _SEP + r"(?P<day>[^（）()]+?)から[）)]$")
END_LINE = re.compile(r"^キーパーソンの終わり[：:](?P<prev>[^（）()]+?)[（(]順位(?P<rank>[0-9０-９]+)" + _SEP + r"(?P<day>[^（）()]+?)まで[）)]$")
HANDOVER_DAY = re.compile(r"^(\d{4})年(\d{1,2})月(\d{1,2})日$")
HANDOVER_ERA_DAY = re.compile(r"^(令和|平成|昭和)(元|\d{1,2})年(\d{1,2})月(\d{1,2})日$")
NO_PREVIOUS = "前の人（その順位の今のキーパーソン）を、受付が読めていない（受付が DB を読んでから渡す）"
# 面接記録の欄（確認点 L-0。正典 v0.13）。effectiveness は案に書かせない（決めごと 5）
SUPPORT_LOG_KEYS = {"quote", "date", "contactKind", "situation", "action", "nextAction", "note"}
SUPPORT_LOG_TEXTS = ("situation", "action", "nextAction", "note")
FULL_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 禁忌・推奨ケアの候補（G-63）：案の欄 → (ラベル, 本人からの関係, 項目, 本文として数字を確かめる項目)
CANDIDATES = {"ngActions": ("NgAction", "MUST_AVOID", {"quote", "action", "riskLevel", "reason"}, ("action", "reason")),
              "carePreferences": ("CarePreference", "REQUIRES", {"quote", "category", "instruction"},
                                  ("category", "instruction"))}
# orgName（原文に書かれた機関の名前）・serviceTypeName は任意（2026-11-11 河原さん）。機関 ID は案に書かせない（N-24）
# howEnded は名前のある関わりに Ongoing だけ（2026-11-12 河原さん。SEM-REC-05）
INVOLVEMENT_KEYS = {"quote", "kind", "orgId", "concerns", "orgName", "serviceTypeName", "howEnded", "endDate", "guardianshipType",
                    "evidenceRecordId"}
# 既にある記録を根拠に、後から足す形（2027-01-02 河原さん。台帳 G-182）で足せない関わり：後見（任意後見を含む）と任意代理
NOT_ADDED_LATER = ("Guardianship", "AgencyContract")
HELD_ID = "evidenceRecordId は、既にある記録の ID（REC-…）"
HELD_RELATION_OWN = ("evidenceRecordId（既にある記録を根拠にする%s）は、自分の記録（OwnCaseRecord）の案にだけ書ける")
NO_CERTAINTY = "根拠の記録 %s の確度を読めていない（受付が記録を読んでから渡す）"
# 任意後見（効力前）：案に書ける後見の類型はこれだけ（2026-12-30 河原さん。台帳 G-129。SCHEMA §4.5、SEMANTICS SEM-GUARD-01）
CONTRACTED = "VoluntaryGuardianshipContracted"
VG_NOT_DONE = re.compile(r"予定|つもり|検討|考えて|したい|これから|未契約|契約[はをも]?(?:まだ)?(?:して|結んで|交わして)い?(?:ない|ません)")
VG_UNCLEAR = re.compile(r"分からない|わからない|不明|かもしれない|かどうか|と思う|らしい|はず|わけではない|とはいえない|とは言えない")
VG_NOT_YET = re.compile(r"(?:まだ)?効力[はが]?(?:まだ)?(?:ない|無い|ありません|(?:生じて|発生して)い?(?:ない|ません))"
                        r"|(?:まだ)?発効してい?(?:ない|ません)|未発効|発効前|効力の?前"
                        r"|監督人[はが]?(?:まだ)?選任されてい?(?:ない|ません)")
# 「監督人がいない」「付いていない」は、効力前の根拠にしない（2026-12-30 河原さん。台帳 G-130）。
# 令和 8 年法律第 45 号の施行の後は、効力が生じるのが任意後見開始の審判の日に変わる（SCHEMA §4.5）。施行の時に、この語の決まりを見直す
VG_ENDED = re.compile(r"解除|取消|取り消|撤回|無効|終了|断っ|断ら|やめ|辞め|止め|破棄|解約|失効|白紙|キャンセル|なくなっ|無くなっ|亡くな|死亡")
VG_CONTEXT = re.compile(r"後見|契約|監督人|公正証書")
VG_IN_EFFECT = re.compile(r"効力[はが]?(?:生じた|生じている|生じました|発生した|発生している|ある|あります)|発効(?:した|している|済)"
                          r"|監督人[はが]?選任され(?:た|ている|ました)|開始の審判|後見[はが]?(?:始まっ|開始し|スタート)")
# 新規の欄（計画 L-イ。台帳 G-124・G-127）：案の欄 → ラベル、本人との関係（型, 本人から出る向きか）、必須、本文として数字を確かめる項目、
# 日付の項目、列挙値を確かめる項目。項目は正典にあるものだけ。親の役割の優先度（priority）は判断を含むので書かせない
NEW_FIELDS = {
    "certificates": {"label": "Certificate", "tie": ("HAS_CERTIFICATE", True), "required": "type", "texts": ("grade",),
                     "dates": ("issuedDate", "nextRenewalDate"), "enum": "certificateType"},
    "conditions": {"label": "Condition", "tie": ("HAS_CONDITION", True), "required": "name", "texts": ("name",),
                   "dates": ("diagnosisDate",)},
    "wishes": {"label": "Wish", "tie": ("HAS_WISH", True), "required": "content", "texts": ("content",), "dates": ()},
    "careRoles": {"label": "CareRole", "tie": ("ROLE_FOR", False), "required": "name", "texts": ("name", "frequency", "note"),
                  "dates": (), "people": ("performedBy",)},
    "publicAssistances": {"label": "PublicAssistance", "tie": ("RECEIVES", True), "required": "type", "texts": (),
                          "dates": ("startDate", "endDate"), "enum": "publicAssistanceType"},
    "lifeHistories": {"label": "LifeHistory", "tie": ("HAS_HISTORY", True), "required": "episode", "texts": ("episode", "era"),
                      "dates": ()},
}
ASK_STAFF = "年月までしか分からない日付は書かない。日を職員に聞く（職員の補足メモから引用する。補わない）"
# 年のある「○月末まで」「○月末日」だけを月の末日と読む（2026-12-30 河原さん。台帳 G-127 (4)）。「ごろ」「頃」が付くものは読まない
# 引用にひと続きで書かれた年月日。「年・月」で書かれたものは「日」まであるときだけ（2026-12-30 河原さん）。「30 日分」「30 日ごろ」は日付に数えない
NOT_A_DAY = r"(?!分|間|目|ごろ|頃|ころ)"
YMD_KANJI = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月(\d{1,2})日" + NOT_A_DAY)
YMD_SEP = re.compile(r"(?<!\d)(?<!\d[-/.])(\d{4})([-/.])(\d{1,2})\2(\d{1,2})(?!\d|[-/.]\d)")
# 年のある「○月末まで」「○月末日」だけを月の末日と読む（2026-12-30 河原さん。台帳 G-127 (4)）。「ごろ」「頃」が付くものは読まない
MONTH_END = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月末(?:まで|日)(?!ごろ|頃|ころ)")
# 和暦（令和・平成・昭和。元年を含む）は点検が西暦に換算する（2026-12-30 河原さん。台帳 G-128）。R9.3.31 などの略記は読まない
ERAS = {"令和": (dt.date(2019, 5, 1), None), "平成": (dt.date(1989, 1, 8), dt.date(2019, 4, 30)),
        "昭和": (dt.date(1926, 12, 25), dt.date(1989, 1, 7))}
ERA_YMD = re.compile(r"(令和|平成|昭和)(元|\d{1,2})年(\d{1,2})月(\d{1,2})日" + NOT_A_DAY)
ERA_MONTH_END = re.compile(r"(令和|平成|昭和)(元|\d{1,2})年(\d{1,2})月末(?:まで|日)(?!ごろ|頃|ころ)")
ENDED = ("Lapsed", "DeclinedByPerson", "EndedByAgency")
ORG_NAME_MIN = 2  # 候補を引く名前の短さの下限（nest.org_candidates.MIN_LENGTH と同じ）
SCHEMA = Path(__file__).resolve().parents[2] / "docs" / "SCHEMA.md"
# 推定の結果の basis → 関わりの inferenceBasis（正典 v0.6。台帳 G-57）。住所も区のコードも持たない
INFERENCE_BASIS = {"AtTheTime": "ResidenceAreaAtTheTime", "CurrentFallback": "CurrentResidenceArea"}
FACT_KEYS = {"quote", "text", "recordKind", "certainty", "providerCertainty", "informantKind", "aboutDate", "heardOn", "toldBy"}
PERSON_KEYS = {"ref", "familyName", "givenName", "familyNameKana", "givenNameKana", "relation"}
# 新しい人と本人との続柄（2026-11-12 河原さん。SEMANTICS SEM-REC-06。台帳 G-102）。案に書けるのは親族の 8 つと主治医・近隣だけ
RELATION_KEYS = {"kind", "quote", "evidenceRecordId"}
# 新しい人をキーパーソンにする（2027-01-02 河原さん。台帳 G-180・G-181。SEMANTICS SEM-REC-06）。書けるのは、自分の記録の案で、
# 職員が原文に足した補足メモの決まった一行があるときだけ（原文の事実からは書かない）。順位はその一行に書かれた数字（Claude が番号を決めない）
KEY_PERSON_KEYS = RELATION_KEYS | {"rank"}
MEMO_HEAD = "キーパーソン"
MEMO_FORM = "キーパーソン：〈呼び方〉（順位 n）"
MEMO_LINE = re.compile(r"^キーパーソン[：:](?P<who>(?:(?!順位)[^（）()0-9０-９])+?)(?:[（(]順位(?P<rank>[0-9０-９]+)[）)])?$")   # 空白を除いた後の形。順位は全角の数字も読む
# 続柄の語のすぐ後ろが「の」か打ち消し：別の人のことがある（「姉の友人」「姉ではない人」。2027-01-02 河原さん。台帳 G-182）
AFTER_WORD = re.compile(r"^(?:の|では?な|じゃな|では?あり|じゃあり|でもな|とは違|とはちが)")
MARKS_AT_ENDS = re.compile(r"^(?:【[^】]*】)+|(?:【[^】]*】)+$")   # 行の初めと終わりの確度の印
PROPOSABLE_RELATIONS = ("Parent", "Child", "Spouse", "Partner", "Sibling", "Grandparent", "Grandchild", "OtherRelative",
                        "PrimaryDoctor", "Neighbor")
DOUBT_NOTE = "続柄の語の後ろに「の」か打ち消しがある。別の人のことでないかを、職員が承認の窓で引用を見て確かめる"
# 既にいる人に続柄を足す案（relations。2027-01-02 河原さん。台帳 G-182）。人の ID・名前は案に書かない。人は、受付の窓で職員が選ぶ
EXISTING_RELATION_KEYS = {"kind", "quote", "rank", "evidenceRecordId"}
EXISTING_ALONG = {"documentKind", "clientId", "facts", "relations"}
EXISTING_NAME = "既にいる人"   # 続柄の語が無い人（支援者など）をキーパーソンにするときの、補足メモの呼び方
EXISTING_MEMO_FORM = "キーパーソン：既にいる人（順位 n）"
PERSON_CHOICE_ERROR = "続柄を足す人が未確定"
RELATIONS_ALONE = ("relations（既にいる人に続柄を足す案）は、それだけで出す（一緒に書けるのは facts だけ。%s は別の案に分ける）")
RELATION_REDO = "続柄を書かない案で出し直せる。その人は本人と結ばれないので、後で結ぶ必要がある"
# 名札（newPeople の ref）。依頼の中の目印で、照会の文には入らない。途中の大文字は許す（2026-11-11 河原さん）
REF = re.compile(r"^[a-z][A-Za-z0-9-]*$")
# 点検が自分で付ける名札。新しい人の名札に使うとぶつかる
RESERVED_REF = re.compile(r"^(client|provider|support-log|(fact|involvement|ngAction|carePreference|estimated-org|change"
                          r"|certificate|condition|wish|careRole|publicAssistance|lifeHistory)-\d+)$")
REF_RULE = "英小文字で始め、英字・数字・ハイフンだけ（例：supportWorker、mother、sister-2）"
DIGITS = re.compile(r"[0-9０-９]+")
WIDE = str.maketrans("０１２３４５６７８９", "0123456789")
MARK = re.compile(r"^\s*【([^】]+)】")
# 原文の確度の印。弱い順。docs/SEMANTICS.md SEM-ENUM-02 から読む（台帳 G-47）
WEAKEST_FIRST = tuple(semantics.certainty_marks())


def _norm(text):
    return re.sub(r"\s+", "", text or "")


def _in_original(quote, original):
    return _norm(quote) in _norm(original)


def _digits(text):
    return {d.translate(WIDE) for d in DIGITS.findall(text or "")}


def _ints(text):
    return {int(d) for d in _digits(text)}


def _era_day(era, year, month, day):
    """和暦の年月日を西暦の日にする。実在しない日、元号の期間に合わない日は None。"""
    start, end = ERAS[era]
    try:
        got = dt.date(start.year + (1 if year == "元" else int(year)) - 1, int(month), int(day))
    except ValueError:
        return None
    return got if start <= got and (end is None or got <= end) else None


def written_dates(lines):
    """文の中に、ひと続きで書かれた日付を拾う（行ごと。行の中の空白は無視し、全角の数字は半角に直す）。
    返り値 {"days": {日: 和暦の書き方 | None}, "ends": {(年, 月): 書き方}, "bad": [元号の期間に合わない書き方]}。
    「年・月」で書かれた日付は「日」まであるときだけ拾う（「11 月 2 級」「11 月 30 名」を日と読まない。2026-12-30 河原さん）。
    「30 日分」「30 日間」「30 日ごろ」は日付に数えない。R9.3.31 のような略記は拾わない。"""
    out = {"days": {}, "ends": {}, "bad": []}
    for line in lines:
        flat = _norm(line).translate(WIDE)
        for y, m, d in YMD_KANJI.findall(flat):
            try:
                out["days"].setdefault(dt.date(int(y), int(m), int(d)), None)
            except ValueError:
                pass
        for y, _, m, d in YMD_SEP.findall(flat):
            try:
                out["days"].setdefault(dt.date(int(y), int(m), int(d)), None)
            except ValueError:
                pass
        for y, m in MONTH_END.findall(flat):
            if 1 <= int(m) <= 12:
                out["ends"].setdefault((int(y), int(m)), "%d 年 %d 月末" % (int(y), int(m)))
        for era, y, m, d in ERA_YMD.findall(flat):
            label = "%s %s 年 %d 月 %d 日" % (era, y, int(m), int(d))
            got = _era_day(era, y, m, d)
            if got is None:
                out["bad"].append(label)
            else:
                out["days"][got] = label
        for era, y, m in ERA_MONTH_END.findall(flat):
            label = "%s %s 年 %d 月末" % (era, y, int(m))
            first = _era_day(era, y, m, 1) if 1 <= int(m) <= 12 else None
            last = first and _era_day(era, y, m, calendar.monthrange(first.year, first.month)[1])
            if not last:  # 月の末日が元号の期間に入らない（例：平成 31 年 5 月末）
                out["bad"].append(label)
            else:
                out["ends"][(last.year, last.month)] = label
    return out


def date_from_quote(value, quote, original=None):
    """案の日付を、その引用と突き合わせる。返り値 (日付の文字列 | None, 止める理由 | None, 換算の注記 | None)。
    YYYY-MM-DD は、その年月日が引用にひと続きで書かれていること（西暦か、令和・平成・昭和。和暦は点検が西暦に換算して確かめ、注記を返す）。
    YYYY-MM は、引用に同じ年月の「○年○月末まで」「○年○月末日」があるときだけ月の末日にする。
    original を渡すと、原文で一行の中に書かれていることも確かめる（行をまたぐ年月日は、別の事柄のことがあるので読まない）。"""
    in_quote = written_dates([quote])
    in_lines = written_dates(original.splitlines()) if original is not None else in_quote
    era_stop = "引用の和暦「%s」は元号の期間に合わない（実在する日でないか、その元号の始まりの前・終わりの後）。%s"
    across = "原文では、この日付が行をまたいで書かれている（別の事柄のことがあるので読まない）。%s"
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}", value):
        key = (int(value[:4]), int(value[5:]))
        if key in in_quote["ends"]:
            if key not in in_lines["ends"]:
                return None, "%r：%s" % (value, across % ASK_STAFF), None
            day = calendar.monthrange(*key)[1]
            return "%s-%02d" % (value, day), None, "引用の「%s」を月の末日 %s-%02d に換算した（点検による換算。台帳 G-127）" % (
                in_quote["ends"][key], value, day)
        if in_quote["bad"]:
            return None, "%r：%s" % (value, era_stop % ("・".join(in_quote["bad"]), ASK_STAFF)), None
        return None, "%r：%s" % (value, ASK_STAFF), None
    try:
        day = dt.date.fromisoformat(value) if isinstance(value, str) and FULL_DATE.match(value) else None
    except ValueError:
        day = None
    if day is None:
        return None, "%r は日付（YYYY-MM-DD の実在する日）でない。%s" % (value, ASK_STAFF), None
    if day in in_quote["days"]:
        if day not in in_lines["days"]:
            return None, "%s：%s" % (value, across % ASK_STAFF), None
        era = in_quote["days"][day]
        return value, None, ("引用の「%s」を西暦 %s に換算した（点検による換算。台帳 G-128）" % (era, value)) if era else None
    if in_quote["bad"]:
        return None, "%s：%s" % (value, era_stop % ("・".join(in_quote["bad"]), ASK_STAFF)), None
    eras = sorted("「%s」は %s" % (label, d.isoformat()) for d, label in in_quote["days"].items() if label)
    if eras:
        return None, "%s：引用の和暦を西暦に直すと %s で、値と違う（補わない・読み替えない）" % (value, "・".join(eras)), None
    extra = sorted({day.year, day.month, day.day} - _ints(quote))
    if (day.year, day.month) in in_quote["ends"]:
        return None, "%s に引用に無い数字 %s がある（補わない。月末の換算は点検が行う。値は %s と書く）" % (
            value, "・".join(str(x) for x in extra) or str(day.day), value[:7]), None
    if extra:
        return None, "%s に引用に無い数字 %s がある（補わない）。%s" % (value, "・".join(str(x) for x in extra), ASK_STAFF), None
    return None, "%s：引用に、この年月日がひと続きで書かれていない（「日」まで書かれた年月日だけを読む。別々の数字を組み合わせて日付を作らない。%s）" % (value, ASK_STAFF), None


def mark_of(quote, original):
    """quote の直後（同じ行）の印から確度を決める。印が無ければ Unspecified。知らない印なら None。
    印は文の直後（句点「。」の後）に置くので、引用が句点を落としていれば句点を一つだけ越えて読む（N-46。2026-11-09 河原さん）。"""
    for line in original.splitlines():
        flat = _norm(line)
        pos = flat.find(_norm(quote))
        if pos < 0:
            continue
        rest = flat[pos + len(_norm(quote)):]
        if rest.startswith("。") and not _norm(quote).endswith("。"):
            rest = rest[1:]
        m = MARK.match(rest)
        if not m:
            return "Unspecified"
        for word, value in WEAKEST_FIRST:
            if word in m.group(1):
                return value
        return None
    return "Unspecified"


def relation_words_in(quote):
    """引用の中の続柄の語を [(語, 値), …] で返す。長い語を先に当て、当たった字は短い語に使わない
    （「祖母」の「母」を Parent に数えない。2026-11-12 河原さんの条件 1）。続柄にしない語（「大丈夫」など）は返さない。"""
    return [(w, v) for w, v, _ in _relation_spans(quote)]


def doubtful_words(quote, words=None):
    """続柄の語のうち、すぐ後ろが「の」か打ち消しのもの（別の人のことがある）。words を渡せば、その語だけを見る。
    「近所の人」のように語そのものに「の」が入るものは、語の後ろを見るので当たらない。"""
    return sorted({w for w, _, rest in _relation_spans(quote) if (words is None or w in words) and AFTER_WORD.match(rest)})



def _relation_spans(quote):
    """[(語, 値, その語のすぐ後ろの文字), …]"""
    text = _norm(quote)
    words = [(w, v) for v, ws in semantics.relation_words().items() for w in ws]
    words += [(w, None) for w in semantics.neutral_relation_words()]
    taken, found = [False] * len(text), []
    for word, value in sorted(words, key=lambda x: -len(x[0])):
        start = text.find(word)
        while start >= 0:
            span = range(start, start + len(word))
            if not any(taken[i] for i in span):
                for i in span:
                    taken[i] = True
                if value is not None:
                    found.append((word, value, text[start + len(word):start + len(word) + 6]))
            start = text.find(word, start + 1)
    return found


def _relations_of(person):
    """新しい人の relation を一覧で返す（一つのオブジェクトも、一覧も受ける）。形が違えば None。"""
    rel = person.get("relation")
    if isinstance(rel, dict):
        return [rel]
    if isinstance(rel, list) and 1 <= len(rel) <= 2 and all(isinstance(x, dict) for x in rel):
        return rel
    return None


def memo_of(quote):
    """補足メモの決まった一行（キーパーソン：〈呼び方〉（順位 n））なら (呼び方, 順位の数字 | None)、違えば None。空白は除いて読む。"""
    found = MEMO_LINE.match(_norm(quote)) if isinstance(quote, str) else None
    return (found.group("who"), int(found.group("rank").translate(WIDE)) if found.group("rank") else None) if found else None


def handover_of(quote):
    """補足メモの交代の一行なら {"form": Handover か End, "prev", "next"（終わりだけなら None）, "rank", "day"（YYYY-MM-DD。年・月・日が
    そろっていない・実在しない日なら None）, "until"（前の人の終わりの日）, "since"（次の人の始まりの日）}、違えば None。
    空白は除き、全角の数字も読む。交代は「その日から次の人」なので、前の人の終わりの日は、その前の日。"""
    text = _norm(quote) if isinstance(quote, str) else ""
    found, form = HANDOVER_LINE.match(text), "Handover"
    if not found:
        found, form = END_LINE.match(text), "End"
    if not found:
        return None
    written, day = found.group("day").translate(WIDE), None
    plain, era = HANDOVER_DAY.match(written), HANDOVER_ERA_DAY.match(written)
    try:
        if plain:
            day = dt.date(*(int(x) for x in plain.groups()))
        elif era:
            day = _era_day(era.group(1), 1 if era.group(2) == "元" else int(era.group(2)), int(era.group(3)), int(era.group(4)))
    except ValueError:
        day = None
    out = {"form": form, "prev": found.group("prev"), "next": found.group("next") if form == "Handover" else None,
           "rank": int(found.group("rank").translate(WIDE)), "day": day.isoformat() if day else None, "until": None, "since": None}
    if day:
        out["until"] = (day - dt.timedelta(days=1)).isoformat() if form == "Handover" else day.isoformat()
        out["since"] = day.isoformat() if form == "Handover" else None
    return out


def is_handover(p):
    """交代の案か（changes に Handover が一つでもある）"""
    changes = p.get("changes") if isinstance(p, dict) else None
    return isinstance(changes, list) and any(isinstance(c, dict) and c.get("kind") == "Handover" for c in changes)


def _same_words(word):
    """その語と同じ人を指すとみなす語（SEM-REC-06 の組の表。組に無い語は、その語だけ）"""
    for group in semantics.same_relation_words():
        if word in group:
            return set(group)
    return {word}


def _is_own_line(quote, original):
    """補足メモの一行が、原文で一行それだけか（確度の印【…】は除く）。前後にほかの文があれば、打ち消しや昔の話のことがある"""
    want = _norm(quote)
    return any(MARKS_AT_ENDS.sub("", _norm(line)) == want for line in (original or "").splitlines())


def _memo_problem(p, rel, fact, original, existing=False, held=False):
    """補足メモの一行として書けない理由と、その呼び方を返す（(理由 | None, 呼び方 | None)）。
    existing：既にいる人に足す続柄（呼び方に「既にいる人」も許す）。held：既にある記録を根拠にする（原文と事実は無い。記録はゲートが照らす）。"""
    if p.get("documentKind") != "OwnCaseRecord":
        return "他の機関の書面だけを根拠に、キーパーソンは書けない。キーパーソンを決めるのは自分の事業所。自分の記録（補足メモ）で出す", None
    quote, rank = rel.get("quote"), rel.get("rank")
    if not held:
        if fact is None:
            return "quote は案の事実の引用のどれか（根拠の記録に結ぶ）", None
        if fact.get("certainty") == "Inference":
            return "根拠が推測（見立て）だけ。キーパーソンは、希望や推測では書かない", None
    text = _norm(quote)
    if not text.startswith(MEMO_HEAD):
        return ("キーパーソンを案に書けるのは、職員が原文に足した補足メモの一行（%s）があるときだけ。原文の事実からは書かない"
                "（打ち消し・昔の話・だれのことかを読み違えるため）。職員に、補足メモの一行を足してもらう（Claude が足さない）" % MEMO_FORM), None
    memo = memo_of(quote)
    if memo is None:
        return "補足メモの書き方が違う。職員に、一行を「%s」の形で書き直してもらう（Claude が書き直さない）" % MEMO_FORM, None
    who, written = memo
    ask = "職員に順位を尋ね、補足メモに「%s」の一行を書いてもらう（Claude が番号を決めない）" % MEMO_FORM
    if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
        return "順位（rank）が無いか、1 以上の整数でない。%s" % ask, who
    if written is None:
        return "順位が引用に書かれていない。%s" % ask, who
    if written != rank:
        return "順位 %d が、引用に書かれた順位（%d）と違う。引用のとおりに書く" % (rank, written), who
    if not held and not _is_own_line(quote, original):
        return ("補足メモは、原文の一行がそれだけであること（前後にほかの文があると、打ち消しや昔の話のことがある）。職員に、"
                "一行を「%s」だけにして書き直してもらう" % MEMO_FORM), who
    names = {w for ws in semantics.relation_words().values() for w in ws}
    if who not in names and not (existing and who == EXISTING_NAME):
        extra = "。続柄の語が無い人（支援者など）は「%s」と書く" % EXISTING_MEMO_FORM if existing else ""
        return ("補足メモの呼び方は、続柄の語の一覧（SEMANTICS SEM-REC-06）にある語ちょうど一つだけ（「姉」「母」など。ほかの字を足さない）%s。"
                "職員に書き直してもらう" % extra), who
    return None, who


def _key_person_problem(p, rel, others, facts_by_quote, original, person):
    """キーパーソンの一件を書けない理由（書ければ None）。others は、同じ人のほかの続柄（姉など）。
    書けるのは、職員が原文に足した補足メモの決まった一行だけ（2027-01-02 河原さん 09:49。台帳 G-181）。原文の事実からは書かない
    （打ち消し・昔の話・だれのことかを、語の一覧では読み分けられない）。"""
    quote = rel.get("quote")
    problem, who = _memo_problem(p, rel, facts_by_quote.get(_norm(quote)) if isinstance(quote, str) else None, original,
                                 held="evidenceRecordId" in rel)
    if problem:
        return problem
    if not others:
        return "キーパーソンにする新しい人には、続柄（姉・母など）も一緒に書く（relation を二つの一覧にする。その人がだれかを照らすため）"
    return _name_problem(p, who, others, person)


def _name_problem(p, who, others, person):
    """補足メモの呼び方（who）と、新しい人の続柄の引用（others[0]）が、同じ人を指すと読めない理由（読めれば None）"""
    same = _same_words(who)
    words = {w for w, _ in relation_words_in(others[0].get("quote"))}
    if not words & same:
        return "補足メモの呼び方（%s）と同じ語が、この人の続柄の引用に無い（続柄の値が同じでも、語が違えば別の人）。別の人のことなら、その人の名札に書く" % who
    if words - same:
        return ("この人の続柄の引用に、続柄の語が二つ以上ある（%s）。どの人のことかが決まらない。続柄が一つだけ読める引用で出し直す"
                % "・".join(sorted(words)))
    if doubtful_words(others[0].get("quote"), same):
        return ("この人の続柄の引用で、続柄の語のすぐ後ろが「の」か打ち消し（別の人のことがある）。続柄が一つだけ、はっきり読める引用で出し直す"
                "（無ければ、職員に確かめる）")
    for other in p.get("newPeople") or []:
        if not isinstance(other, dict) or other is person:
            continue
        for r in _relations_of(other) or []:
            if r.get("kind") != "KeyPerson" and {w for w, _ in relation_words_in(r.get("quote"))} & same:
                return "同じ案に、補足メモの呼び方（%s）に当たる新しい人が二人いる。どの人のことかが決まらない。職員に確かめる" % who
    return None


def _check_relations(p, errors, original=None, warnings=None, held_certainty=None, held=None):
    """newPeople の relation（続柄）の点検（SEM-REC-06）。止めるときは理由に止まった語と、出し直し方を出す。
    relation は、一つのオブジェクトか、二つまでの一覧（姉などの続柄一つ＋KeyPerson 一つ。2027-01-02 河原さん。台帳 G-180）。"""
    quotes = {_norm(f.get("quote")) for f in p.get("facts") or [] if isinstance(f.get("quote"), str)}
    facts_by_quote = {_norm(f.get("quote")): f for f in p.get("facts") or [] if isinstance(f, dict) and isinstance(f.get("quote"), str)}
    kinds = canon.load(SCHEMA)["enums"]["clientRelationKind"]
    for person in p.get("newPeople") or []:
        if not isinstance(person, dict) or "relation" not in person:
            continue
        where = "newPeople の %s の relation" % person.get("ref")
        rels = _relations_of(person)
        if rels is None:
            errors.append("%s は {kind, quote} のオブジェクト（キーパーソンにするときは、続柄と KeyPerson の二つの一覧）。%s" % (where, RELATION_REDO))
            continue
        keys = [r for r in rels if r.get("kind") == "KeyPerson"]
        others = [r for r in rels if r.get("kind") != "KeyPerson"]
        if len(keys) > 1 or len(others) > 1:
            errors.append("%s の一覧は、続柄一つと KeyPerson 一つまで。%s" % (where, RELATION_REDO))
            continue
        for rel in rels:
            allowed = KEY_PERSON_KEYS if rel.get("kind") == "KeyPerson" else RELATION_KEYS
            before = len(errors)
            for k in sorted(set(rel) - allowed):
                errors.append("%s に %s という項目は無い（確度は書かない。根拠の記録から写す。直さずに止める）" % (where, k))
            kind, quote = rel.get("kind"), rel.get("quote")
            on_record, rid = "evidenceRecordId" in rel, rel.get("evidenceRecordId")
            if on_record:  # 既にある記録を根拠に、後から足す形（台帳 G-182）。記録と照らすのは受付とゲート
                if p.get("documentKind") != "OwnCaseRecord":
                    errors.append("%s: %s" % (where, HELD_RELATION_OWN % "続柄"))
                if not ids.is_valid_id(rid, "REC"):
                    errors.append("%s: %s" % (where, HELD_ID))
                    continue
                if not isinstance(quote, str) or not quote.strip():
                    errors.append("%s: 根拠の引用（quote）が要る（記録に残っている引用の中にある文字を、一字も変えずに書く）" % where)
                    continue
                if held is not None:
                    held.append({"where": where, "evidenceRecordId": rid, "quote": quote, "kind": kind, "rank": rel.get("rank"),
                                 "_from": before})
            if kind not in kinds:
                errors.append("%s の kind %r は案に書ける続柄の値（%s）のどれか。%s" % (where, kind, "・".join(PROPOSABLE_RELATIONS), RELATION_REDO))
                continue
            if kind == "KeyPerson":
                problem = _key_person_problem(p, rel, others, facts_by_quote, original, person)
                if problem:
                    errors.append("%s の kind KeyPerson は、このままでは案に書けない：%s。%s" % (where, problem, RELATION_REDO))
                continue
            if kind not in PROPOSABLE_RELATIONS:
                errors.append("%s の kind %s は判断や役割の評価を含むので案に書けない（KeyPerson は職員が決める）。%s" % (where, kind, RELATION_REDO))
                continue
            if not on_record and (not isinstance(quote, str) or _norm(quote) not in quotes):
                errors.append("%s の quote は案の事実の引用のどれか（根拠の記録に結ぶ）。%s" % (where, RELATION_REDO))
                continue
            found = relation_words_in(quote)
            if kind not in {v for _, v in found}:
                if found:
                    errors.append("%s の続柄 %s：引用の続柄の語は %s で、%s の語が無い。%s" % (
                        where, kind, "・".join("「%s」（%s）" % (w, v) for w, v in found), kind, RELATION_REDO))
                elif on_record:
                    errors.append("%s の続柄 %s：続柄の語が、指した引用（evidenceRecordId の記録の引用のうち、quote に書いた所）に無い"
                                  "（語の一覧は SEMANTICS SEM-REC-06）。%s" % (where, kind, RELATION_REDO))
                else:
                    errors.append("%s の続柄 %s：続柄の語が引用に無い（原文に続柄が書いてあるときだけ書く。語の一覧は SEMANTICS SEM-REC-06）。%s"
                                  % (where, kind, RELATION_REDO))
            elif warnings is not None and not keys and doubtful_words(quote, {w for w, v in found if v == kind}):
                warnings.append("%s：%s" % (where, DOUBT_NOTE))   # 引用の中身は入れない（台帳 G-182）
    for h in held or []:  # 確度は、受付が読んだ記録から写す。読めていなければ作らない
        if len(errors) > h.pop("_from"):
            continue
        certainty = (held_certainty or {}).get(h["evidenceRecordId"])
        if certainty is None:
            errors.append("%s: %s" % (h["where"], NO_CERTAINTY % h["evidenceRecordId"]))
        elif h["kind"] == "KeyPerson" and certainty == "Inference":
            errors.append("%s: 根拠の記録 %s が推測（見立て）。キーパーソンは、希望や推測では書かない" % (h["where"], h["evidenceRecordId"]))


def _check_existing_relations(p, original, errors, warnings, person_id, held_certainty):
    """既にいる人に続柄を足す案（relations）の点検（2027-01-02 河原さん。台帳 G-182）。一回に一件。人は案に書かず、受付の窓で職員が選ぶ。
    返り値は (人を選ぶ窓に渡すもの | None, 既にある記録を根拠にする続柄の一覧)。理由・注意に、引用の中身を入れない。"""
    if "relations" not in p:
        if person_id is not None:
            errors.append("職員が選んだ人（existing_person_id）は、relations のある案のときだけ渡す")
        return None, []
    rels = p["relations"]
    others = sorted(k for k in set(p) & TOP_KEYS - EXISTING_ALONG if _filled(p[k]) or k in ("newPeople", "involvements", "supportLog", "changes"))
    if others:
        errors.append(RELATIONS_ALONE % "・".join(others))
    if p.get("documentKind") != "OwnCaseRecord":
        errors.append("relations（既にいる人に続柄を足す案）は、自分の記録（OwnCaseRecord）の案にだけ書ける。他の機関の書面だけを根拠に、"
                      "既にいる人の続柄は足せない")
    if not isinstance(rels, list) or len(rels) != 1 or not isinstance(rels[0], dict):
        errors.append("relations は、{kind, quote} を一件だけ入れた一覧（一回に一件。職員が一人ずつ窓で選ぶ）")
        return None, []
    if person_id is not None and not ids.is_valid_id(person_id, "PER"):
        errors.append("職員が選んだ人は、人の ID（PER-…）でなければならない")
    rel, where, held = rels[0], "relations 1", []
    before = len(errors)
    for k in sorted(set(rel) - EXISTING_RELATION_KEYS):
        errors.append("%s に %s という項目は無い（人の ID・名前・日付・確度は書かない。人は、受付の窓で職員が選ぶ。直さずに止める）" % (where, k))
    kind, quote, rid = rel.get("kind"), rel.get("quote"), rel.get("evidenceRecordId")
    kinds = canon.load(SCHEMA)["enums"]["clientRelationKind"]
    on_record = "evidenceRecordId" in rel
    if kind not in kinds or (kind != "KeyPerson" and kind not in PROPOSABLE_RELATIONS):
        errors.append("%s の kind %r は、案に書ける続柄の値（%s）か KeyPerson のどれか（判断や役割の評価を含む値は書けない）"
                      % (where, kind, "・".join(PROPOSABLE_RELATIONS)))
    if on_record and not ids.is_valid_id(rid, "REC"):
        errors.append("%s: evidenceRecordId は、既にある記録の ID（REC-…）" % where)
    if not isinstance(quote, str) or not quote.strip():
        errors.append("%s: 根拠の引用（quote）が要る" % where)
        return None, []
    facts = {_norm(f.get("quote")): f for f in p.get("facts") or [] if isinstance(f, dict) and isinstance(f.get("quote"), str)}
    fact = facts.get(_norm(quote))
    if not on_record and fact is None:
        errors.append("%s: quote は案の事実の引用のどれか（根拠の記録に結ぶ）。既にある記録を根拠にするときは、evidenceRecordId に"
                      "その記録の ID を書く" % where)
    name = None
    if kind == "KeyPerson":
        problem, name = _memo_problem(p, rel, fact, original, existing=True, held=on_record)
        if problem and len(errors) == before:
            errors.append("%s の kind KeyPerson は、このままでは案に書けない：%s" % (where, problem))
    elif kind in PROPOSABLE_RELATIONS:
        if "rank" in rel:
            errors.append("%s: rank（順位）は KeyPerson のときだけ書く" % where)
        found = relation_words_in(quote)
        if kind not in {v for _, v in found}:
            errors.append("%s の続柄 %s：その続柄の語が引用に無い（原文に続柄が書いてあるときだけ書く。語の一覧は SEMANTICS SEM-REC-06）"
                          % (where, kind))
        elif doubtful_words(quote, {w for w, v in found if v == kind}):
            warnings.append("%s：%s" % (where, DOUBT_NOTE))
    if on_record and len(errors) == before:
        certainty = (held_certainty or {}).get(rid)
        if certainty is None:
            errors.append("%s: 根拠の記録 %s の確度を読めていない（受付が記録を読んでから渡す）" % (where, rid))
        elif kind == "KeyPerson" and certainty == "Inference":
            errors.append("%s: 根拠の記録が推測（見立て）。キーパーソンは、希望や推測では書かない" % where)
        held = [{"where": where, "evidenceRecordId": rid, "quote": quote, "kind": kind, "rank": rel.get("rank")}]
    if len(errors) > before:
        return None, []
    needs = {"kind": kind, "rank": rel.get("rank"), "name": name}
    if person_id is None:
        errors.append("%s。受付が Mac に出す窓で、職員が選ぶ（案に人の ID・名前を書かない）" % PERSON_CHOICE_ERROR)
    return needs, held


def receiver_certainty(provider):
    """他の機関から受けた事実の、受けた側から見た確度。提供元より強くしない（ADR D4、tsunagu-net BRS-44 と同じ）。"""
    return provider if provider in ("Inference", "Unspecified") else "Hearsay"


def guardianship_not_clear(quote, original=None, concerns=None):
    """任意後見（効力前）の案にしてよいかを、引用と原文で確かめる。よければ None、だめなら理由。
    任意後見の契約をしたことと、まだ効力が無いことが、はっきり書かれているときだけ通す。
    語の決まりで読むので、すべての言い回しは拾えない。迷う書き方は止める（決めるのは人。2026-12-30 河原さん。台帳 G-130）。"""
    text = _norm(quote)
    if "任意後見" not in text:
        return "引用に「任意後見」と書かれていない"
    if VG_ENDED.search(text):
        return "契約が今は無いと読める（解除・取消し・撤回・無効・終了・断ったなど）"
    if not ("契約" in text or "公正証書" in text) or VG_NOT_DONE.search(text):
        return "任意後見の契約をしたことが、引用からはっきり読めない"
    words = relation_words_in(quote)
    if words and concerns is None:
        return ("引用に続柄の語（%s）があり、誰の関わりか（concerns）が書かれていない。誰の契約かを職員に聞く"
                "（本人以外の人の契約なら、その人の関わりにする）" % "・".join(sorted({w for w, _ in words})))
    if VG_UNCLEAR.search(text):
        return "効力の有無が読めない（はっきりしない書き方）"
    if VG_IN_EFFECT.search(VG_NOT_YET.sub("", text)):
        return "効力が生じていると読める（効力の後の任意後見は、今は案に書けない）"
    if not VG_NOT_YET.search(text):
        return "効力の有無が読めない（まだ効力が無いことが引用に書かれていない）"
    for sentence in re.split(r"[。\n]", original or ""):  # 引用の外も読む。後で効力が生じた・解除したと書かれていないか
        flat = _norm(sentence)
        if not flat or flat in text:
            continue
        if VG_IN_EFFECT.search(VG_NOT_YET.sub("", flat)):
            return "原文のほかの所に、効力が生じていると読める文がある（「%s」）" % sentence.strip()[:30]
        if VG_CONTEXT.search(flat) and VG_ENDED.search(flat):
            return "原文のほかの所に、契約が今は無いと読める文がある（「%s」）" % sentence.strip()[:30]
    return None


def _check_involvements(p, estimate, errors, warnings, original=None, held_certainty=None, held=None):
    """N-24a。関わりの案の点検。concerns は誰の関わりか（既定は本人。既にいる人の PER-… か newPeople の ref。正典 v0.7。台帳 G-60）。"""
    people = {x.get("ref") for x in p.get("newPeople") or []}
    quotes = {_norm(f.get("quote")) for f in p.get("facts") or [] if isinstance(f.get("quote"), str)}
    views = {_norm(f.get("quote")) for f in p.get("facts") or [] if isinstance(f.get("quote"), str) and f.get("certainty") == "Inference"}
    offered = {c["orgId"]: c.get("kind") for c in (estimate or {}).get("candidates", [])}
    kinds = canon.load(SCHEMA)["enums"]["involvementKind"]
    for n, inv in enumerate(p.get("involvements") or [], start=1):
        where = "関わり %d" % n
        if not isinstance(inv, dict):
            errors.append("%s: オブジェクトでなければならない" % where)
            continue
        for k in sorted(set(inv) - INVOLVEMENT_KEYS):
            errors.append("%s: %s という項目は無い（確度は書かない。点検が決める。窓口までは絞らない）" % (where, k))
        on_record, rid, before = "evidenceRecordId" in inv, inv.get("evidenceRecordId"), len(errors)
        if on_record:  # 既にある記録を根拠に、後から足す形（2027-01-02 河原さん。台帳 G-182）。記録と照らすのは受付とゲート
            later = "原文を添えて、新しい記録として出す"
            if p.get("documentKind") != "OwnCaseRecord":
                errors.append("%s: %s" % (where, HELD_RELATION_OWN % "関わり"))
            if not ids.is_valid_id(rid, "REC"):
                errors.append("%s: %s" % (where, HELD_ID))
            if not isinstance(inv.get("quote"), str) or not inv["quote"].strip():
                errors.append("%s: 根拠の引用（quote）が要る（記録に残っている引用の中にある文字を、一字も変えずに書く）" % where)
            if inv.get("kind") in NOT_ADDED_LATER:
                errors.append("%s: 後見（任意後見を含む）・任意代理の関わりは、既にある記録を根拠に後から足せない"
                              "（原文の全体を読んで確かめる決まり）。%s" % (where, later))
            if inv.get("orgName") is None:
                errors.append("%s: evidenceRecordId を書いて後から足せるのは、機関の名前（orgName）が引用に書かれた関わりだけ" % where)
            if inv.get("concerns") is not None:
                errors.append("%s: 本人以外の人の関わりは、既にある記録を根拠に後から足せない（どの本人の記録かを照らせない）。%s" % (where, later))
            if "endDate" in inv:
                errors.append("%s: endDate（終了予定日）は、後から足す形では書けない。%s" % (where, later))
            if len(errors) == before:
                if (held_certainty or {}).get(rid) is None:
                    errors.append("%s: %s" % (where, NO_CERTAINTY % rid))
                elif held is not None:
                    held.append({"where": where, "evidenceRecordId": rid, "quote": inv["quote"]})
        elif _norm(inv.get("quote")) not in quotes:
            errors.append("%s: quote は案の事実の引用のどれか（根拠の記録に結ぶ）" % where)
        if inv.get("kind") not in kinds:
            errors.append("%s: kind %r は involvementKind のどれか" % (where, inv.get("kind")))
        elif inv["kind"] == "Guardianship":
            gtype = inv.get("guardianshipType")
            if gtype != CONTRACTED:
                errors.append("%s: 後見（Guardianship）の関わりで案に書けるのは、任意後見受任者（guardianshipType %s。効力前）だけ（%r は書けない）。"
                              "ほかの類型は案にせず、事実の記録としてだけ残す。後見は推定で作らない" % (where, CONTRACTED, gtype))
            elif isinstance(inv.get("quote"), str):
                why = guardianship_not_clear(inv["quote"], original, inv.get("concerns"))
                if why is None and _norm(inv["quote"]) in views:
                    why = "根拠が見立て（確度 推測）の記録だけ（推測だけで後見の関わりにしない）"
                if why:
                    errors.append("%s: 任意後見（効力前。%s）の案は、契約をしたことと、まだ効力が無いことが引用にはっきり書かれているときだけ：%s。"
                                  "案にせず、事実の記録としてだけ残す" % (where, CONTRACTED, why))
                else:
                    warnings.append("%s: 任意後見（効力前）の案。承認の前に、誰の契約か、解除されていないか、効力が生じていないかを原文で確かめる"
                                    "（点検は語の決まりで読むので、すべての言い回しは拾えない）" % where)
            if inv.get("orgId") is not None:
                errors.append("%s: 後見の関わりを、住所からの推定の候補（orgId）に結ばない（受任者を推定しない。原文に無ければ未確定のまま）" % where)
        elif "guardianshipType" in inv:
            errors.append("%s: guardianshipType は kind が Guardianship の関わりにだけ書ける（kind %r）" % (where, inv.get("kind")))
        org = inv.get("orgId")
        if org is not None and org not in offered:
            errors.append("%s: orgId %r は担当機関の推定の候補に無い（候補の中から選ぶ。選べなければ書かない）" % (where, org))
        name = inv.get("orgName")
        if name is not None:
            if not isinstance(name, str) or len(_norm(name)) < ORG_NAME_MIN:
                errors.append("%s: orgName は原文に書かれた機関の名前（%d 字以上の文字列。%r）" % (where, ORG_NAME_MIN, name))
            elif _norm(name) not in _norm(inv.get("quote") if isinstance(inv.get("quote"), str) else ""):
                errors.append("%s: orgName %r がこの関わりの quote（根拠の記録の引用）に無い（引用に書かれた名前だけを写す）" % (where, name))
        if name is not None and org is not None:
            errors.append("%s: orgName と orgId（住所からの推定の候補）を一つの関わりに両方書かない（確度の決まりが違う。SEM-REC-05）" % where)
        if name is not None and p.get("documentKind") == "ProvisionDocument":
            errors.append("%s: 情報提供の書面の関わりに orgName を書いたときの扱いは決めていない（決めるまで止める）" % where)
        ended = inv.get("howEnded")
        if ended is not None:
            if name is None:
                errors.append("%s: howEnded は機関の名前（orgName）のある関わりにだけ書ける（名前の無い関わりはいつも Unknown）" % where)
            elif ended in ENDED:
                errors.append("%s: howEnded %r：終わった関わりは今は案に書けない。事実の記録としては入る" % (where, ended))
            elif ended != "Ongoing":
                errors.append("%s: howEnded に書けるのは Ongoing だけ（原文から今も続いていると読めるとき。%r）" % (where, ended))
        if "endDate" in inv:
            if name is None:
                errors.append("%s: endDate（終了予定日）は機関の名前（orgName）のある関わりにだけ書ける" % where)
            elif isinstance(inv.get("quote"), str):
                fixed, why, note = date_from_quote(inv["endDate"], inv["quote"], original)
                if why:
                    errors.append("%s: endDate %s" % (where, why))
                else:
                    inv["endDate"] = fixed
                    if note:
                        inv["_note"] = note
                        warnings.append("%s: endDate は%s" % (where, note))
        service = inv.get("serviceTypeName")
        if service is not None and (not isinstance(service, str) or not service.strip()):
            errors.append("%s: serviceTypeName は原文に書かれたサービスの種類の文字列（%r）" % (where, service))
        target = inv.get("concerns")
        if target is not None and not (ids.is_valid_id(target, "PER") or target in people):
            errors.append("%s: concerns %r は既にいる人の ID（PER-…）か newPeople の ref（名前で結び付けない）" % (where, target))
        elif target is not None and org is not None:
            errors.append("%s: 住所からの推定で選んだ機関では、本人以外の人の関わりを作らない（住所が本人と違うことがある）" % where)
        if org is not None and org in offered and offered[org] == "GuardianshipCenter" and inv.get("kind") != "Consultation":
            errors.append("%s: 成年後見センターを推定で選んだ関わりは Consultation だけ（後見制度の相談の窓口。%r は作らない）" % (where, inv.get("kind")))


# 失効の案（正典 v0.16。SEM-EXP-01。2027-01-01 河原さん。台帳 G-167）
DATE_GUIDE = ("終わりの日（validTo）%s は、根拠の引用に「日」まで書かれた日付とも、根拠の記録の聞いた日（heardOn）・出来事の日（aboutDate）とも"
              "合わない（年月までの日付、実在しない日も受けない）。終わりの日を推し量って決めない。職員の補足メモ（いつからかを書いたもの）を"
              "原文にして、新しい記録を根拠に出し直す")
SOURCE_WORDS = {"quote": "根拠の引用に書かれた日付", "heardOn": "根拠の記録の「聞いた日」", "aboutDate": "根拠の記録の「出来事の日」"}


def date_source(day, quote, heard_on=None, about_date=None):
    """終わりの日が、根拠のどこから来たか。返り値 (種類, 換算した書き方 | None) か None（どこにも無い）。
    種類は quote（引用に「日」まで書かれた日付。和暦と「○年○月末まで」は、今の受付と同じ換算）・heardOn（聞いた日）・aboutDate（出来事の日）。
    受付・ゲート・承認の窓が同じこれを使う。"""
    text = semantics.iso_day(day)
    try:
        date = dt.date.fromisoformat(text or "")
    except ValueError:
        return None
    found = written_dates([quote or ""])
    if date in found["days"]:
        return "quote", found["days"][date]
    if date.day == calendar.monthrange(date.year, date.month)[1] and (date.year, date.month) in found["ends"]:
        return "quote", found["ends"][(date.year, date.month)]
    if text == semantics.iso_day(heard_on):
        return "heardOn", None
    if text == semantics.iso_day(about_date):
        return "aboutDate", None
    return None


TWO_DATES = ("根拠の引用に、違う日付が二つ以上ある。どれが終わりの日かを職員に確かめる"
             "（受診した日・聞いた日を、終わりの日と取り違えない）。承認の窓でも、引用を読んで確かめる")


def quote_days(quote):
    """引用に「日」まで書かれた日付（月末の書き方は、その月の末日）を、重なりを除いて古い順に返す。
    二つ以上あるときは、どれが終わりの日かを人が確かめる（2027-01-01 河原さん。台帳 G-168）。"""
    found = written_dates([quote or ""])
    days = set(found["days"]) | {dt.date(y, m, calendar.monthrange(y, m)[1]) for y, m in found["ends"]}
    return [d.isoformat() for d in sorted(days)]


HELD_FIELDS = ("ngActions", "carePreferences", "certificates", "conditions", "wishes", "careRoles", "publicAssistances", "lifeHistories")
HELD_OWN = ("evidenceRecordId（既にある記録を根拠にする事実）は、自分の記録（OwnCaseRecord）の案にだけ書ける。他の機関の書面の記録を"
            "根拠にするときも、自分の記録の案の形で、evidenceRecordId にその記録の ID を書く")


def _held_only(p):
    """どれも既にある記録を根拠にする案（失効の案と、事実を書く八つの欄。事実も原文も要らない。台帳 G-167・G-173）。"""
    if not isinstance(p, dict) or (p.get("facts") or []):
        return False
    items = []
    for person in p.get("newPeople") or []:  # 新しい人の続柄（台帳 G-182）
        if isinstance(person, dict) and "relation" in person:
            items += _relations_of(person) or [None]
    for key in ("changes", "relations", "involvements") + HELD_FIELDS:
        value = p.get(key)
        if value is None:
            continue
        if not isinstance(value, list):
            return False
        items += value
    return bool(items) and all(isinstance(x, dict) and x.get("evidenceRecordId") is not None for x in items)


def _check_held(p, where, label, item, texts, dates, errors, held):
    """既にある記録を根拠にする事実の一件（台帳 G-173）。ここで見るのは形と数字と日付まで（DB を使わない）。
    数字と日付は、記録の引用の全体ではなく、案の引用（指した部分）と比べる。記録と照らすのは受付とゲート。
    返り値は、その引用（形が違えば None）。"""
    before = len(errors)
    rid, quote = item.get("evidenceRecordId"), item.get("quote")
    if p.get("documentKind") != "OwnCaseRecord":
        errors.append("%s: %s" % (where, HELD_OWN))
    if not ids.is_valid_id(rid, "REC"):
        errors.append("%s: evidenceRecordId は、既にある記録の ID（REC-…）（%r）" % (where, rid))
    if not isinstance(quote, str) or not quote.strip():
        errors.append("%s: 根拠の引用（quote）が要る（記録に残っている引用の中にある文字を、一字も変えずに書く）" % where)
        return None
    extra = sorted(set().union(*(_digits(item.get(t)) for t in texts if isinstance(item.get(t), str))) - _digits(quote))
    if extra:
        errors.append("%s: 指した引用に無い数字 %s がある（補わない。記録の引用のほかの所にあっても、指した所に無ければ書かない）"
                      % (where, "・".join(extra)))
    raw = {d: item[d] for d in dates if d in item}
    held.append({"where": where, "label": label, "evidenceRecordId": rid, "quote": quote, "dates": raw, "_from": before})
    return quote


def _is_withdraw(p):
    """取り消しの案か（changes に、種類が Withdraw のものがある）。"""
    changes = p.get("changes") if isinstance(p, dict) else None
    return isinstance(changes, list) and any(isinstance(c, dict) and c.get("kind") == "Withdraw" for c in changes)


def _filled(value):
    return value not in (None, "", [], {})


def _check_withdraw(p, original):
    """取り消しの案（正典 v0.17。2027-01-01 河原さん。台帳 G-170）。一回に一件。ほかのものと一緒に出さない。原文は要らない。
    理由は案に書かせない（職員が、承認のときに窓に打つ）。止める理由に、案に書かれた文を入れない（欄の名前と ID だけ）。"""
    errors = []
    changes = p["changes"]
    for k in sorted(set(p) - TOP_KEYS):
        errors.append("案に %s という項目は無い（直さずに止める）" % k)
    if p.get("documentKind") != "OwnCaseRecord":
        errors.append("取り消しの案は、自分の記録（OwnCaseRecord）の形で出す（documentKind）。書面の案と一緒に出さない")
    if isinstance(original, str) and original.strip():
        errors.append("取り消しの案に、原文は要らない（original は空にする）。理由は、職員が承認のときに窓に打つ。Claude は受け取らない")
    for k in sorted(k for k in set(p) & TOP_KEYS - {"documentKind", "clientId", "changes"} if _filled(p[k])):
        errors.append("取り消しの案は、ほかのもの（%s）と一緒に出せない。取り消しの案だけで出す" % k)
    if "relations" in p:
        errors.append(RELATIONS_ALONE % "changes")
    withdraws = [c for c in changes if isinstance(c, dict) and c.get("kind") == "Withdraw"]
    if len(withdraws) != len(changes):
        errors.append("取り消しの案は、失効の案など、ほかの changes と一緒に出せない。取り消しの案だけで出す")
    if len(withdraws) > 1:
        errors.append("取り消しの案は、一回に一件（%d 件ある）。一件ずつ出し、職員が一件ずつ窓で確かめる" % len(withdraws))
    for n, c in enumerate(changes, start=1):
        if not isinstance(c, dict) or c.get("kind") != "Withdraw":
            continue
        where = "changes %d" % n
        for k in sorted(set(c) - WITHDRAW_KEYS):
            if k == "reason":
                errors.append("%s: reason という項目は無い。取り消しの理由は、案に書かない。職員が、承認のときに Mac の窓に打つ"
                              "（Claude は受け取らない・尋ねない）" % where)
            else:
                errors.append("%s: %s という項目は無い（取り消しの案に書くのは kind と targetId だけ。根拠の引用・日付は要らない）" % (where, k))
        target = c.get("targetId")
        label = WITHDRAW_TARGET_BY_PREFIX.get(target[:3]) if isinstance(target, str) else None
        if label is None or not ids.is_valid_id(target, target[:3]):
            errors.append("%s: targetId は、既にある禁忌（NGA-…）・推奨ケア（CPF-…）・記録（REC-…）・承認済みの失効の案（CHP-…）の ID" % where)
    return errors


def _withdraw_request(p, actor_staff_id, request_id):
    c = p["changes"][0]
    label = WITHDRAW_TARGET_BY_PREFIX[c["targetId"][:3]]
    node = {"ref": "change-1", "label": "ChangeProposal", "origin": "AiExtracted",
            "properties": {"kind": "Withdraw", "targetLabel": label, "targetId": c["targetId"], "payload": "{}"}}
    rels = [{"type": "ABOUT", "from": "change-1", "to": {"label": "Client", "id": p["clientId"]}},
            {"type": "TARGETS", "from": "change-1", "to": {"label": label, "id": c["targetId"]}}]
    return {"requestId": request_id, "actorStaffId": actor_staff_id, "nodes": [node], "relationships": rels}


def _check_changes(p, original, errors, warnings):
    """失効の案（正典 v0.16。台帳 G-167）。返り値は、既にある記録を根拠にする案の一覧（受付が DB の記録と照らす）。"""
    changes = p.get("changes")
    if changes is None:
        return []
    if not isinstance(changes, list):
        errors.append("changes は一覧（[{…}]）でなければならない")
        p["changes"] = []
        return []
    if changes and p.get("documentKind") != "OwnCaseRecord":
        errors.append("changes（失効の案）は、自分の記録（OwnCaseRecord）の案にだけ書ける。他の機関の書面の内容を根拠にするときは、"
                      "先に書面の記録を入れて承認し、その記録を evidenceRecordId で指す")
    facts = {_norm(f.get("quote")): f for f in p.get("facts") or [] if isinstance(f, dict) and isinstance(f.get("quote"), str)}
    held, seen = [], set()
    for n, c in enumerate(changes, start=1):
        where = "changes %d" % n
        if not isinstance(c, dict):
            errors.append("%s: オブジェクトでなければならない" % where)
            continue
        before = len(errors)
        for k in sorted(set(c) - CHANGE_KEYS):
            errors.append("%s: %s という項目は無い（直さずに止める。変えられるのは終わりの日 validTo だけ）" % (where, k))
        if c.get("kind") != "Expire":
            errors.append("%s: kind は Expire（失効）か Withdraw（取り消し。取り消しの案だけで、一件ずつ出す）（%r。交代は、まだ受けない）"
                          % (where, c.get("kind")))
        target = c.get("targetId")
        label = CHANGE_TARGET_BY_PREFIX.get(target[:3]) if isinstance(target, str) else None
        if label is None or not ids.is_valid_id(target, target[:3]):
            errors.append("%s: targetId は、既にある禁忌の ID（NGA-…）か推奨ケアの ID（CPF-…）（%r）" % (where, target))
            label = None
        elif target in seen:
            errors.append("%s: 同じ対象（%s）の失効の案が、この案の中に二つある。一つにする" % (where, target))
        seen.add(target)
        quote, record_id, day = c.get("quote"), c.get("evidenceRecordId"), c.get("validTo")
        if not isinstance(quote, str) or not quote.strip():
            errors.append("%s: 根拠の引用（quote）が要る" % where)
            continue
        if record_id is not None:  # (イ) 既にある有効な記録を根拠にする
            if not ids.is_valid_id(record_id, "REC"):
                errors.append("%s: evidenceRecordId は、既にある記録の ID（REC-…）（%r）" % (where, record_id))
            try:
                full = isinstance(day, str) and bool(FULL_DATE.match(day)) and bool(dt.date.fromisoformat(day))
            except ValueError:
                full = False
            if not full:
                errors.append("%s: %s" % (where, DATE_GUIDE % repr(day)))
            if len(errors) == before:
                held.append({"n": n, "evidenceRecordId": record_id, "quote": quote, "validTo": day,
                             "fromQuote": date_source(day, quote) is not None})
            continue
        fact = facts.get(_norm(quote))  # (ア) 同じ案の新しい記録を根拠にする
        if fact is None:
            errors.append("%s: quote は案の事実の引用のどれか（その記録を根拠に結ぶ）。既にある記録を根拠にするときは、"
                          "evidenceRecordId にその記録の ID を書く" % where)
            continue
        fixed, why, note = date_from_quote(day, fact["quote"], original)
        if fixed is None and isinstance(day, str) and FULL_DATE.match(day) and date_source(day, None, fact.get("heardOn"), fact.get("aboutDate")):
            fixed, note = day, None
        if fixed is None:
            errors.append("%s: %s" % (where, DATE_GUIDE % repr(day)))
        else:
            c["validTo"] = fixed
            if note:
                warnings.append("%s: 終わりの日。%s" % (where, note))
            if len(quote_days(fact["quote"])) > 1:
                warnings.append("%s: %s" % (where, TWO_DATES))
        if fact.get("certainty") == "Inference" and label == "NgAction":
            errors.append("%s: 根拠が見立て（確度 推測）の記録だけの、禁忌の失効の案は作らない（推測だけで禁忌を外さない）。"
                          "確かめた記録を根拠に出し直す" % where)
        elif fact.get("certainty") == "Inference" and label:
            warnings.append("%s: 根拠が見立て（確度 推測）の記録だけの、推奨ケアの失効の案。承認の前に、今も要らない支え方かを確かめる" % where)
    return held


def _check_candidates(p, errors, warnings, held=None):
    """G-63。禁忌・推奨ケアの候補は、同じ案の事実の引用を根拠に指す。確度を持たせない。引用に無い数字を足さない。
    根拠が見立て（Inference）の記録だけなら、禁忌は止め、推奨ケアは注意を出して通す（確認点 L-0 の決めごと 8）。"""
    quotes = {_norm(f.get("quote")): f.get("quote") for f in p.get("facts") or [] if isinstance(f.get("quote"), str)}
    views = {_norm(f.get("quote")) for f in p.get("facts") or [] if isinstance(f.get("quote"), str) and f.get("certainty") == "Inference"}
    for key, (label, _, keys, texts) in CANDIDATES.items():
        for n, cand in enumerate(p.get(key) or [], start=1):
            where = "%s %d" % (key, n)
            if not isinstance(cand, dict):
                errors.append("%s: オブジェクトでなければならない" % where)
                continue
            for k in sorted(set(cand) - keys - {"evidenceRecordId"}):
                note = ("確度は根拠の事実のものを引き継ぐ" if k == "certainty"
                        else "優先度は職員が決める。案に書かない" if k == "priority" else "直さずに止める")
                errors.append("%s: %s という項目は無い（%s）" % (where, k, note))
            if "evidenceRecordId" in cand:  # 既にある記録を根拠にする（台帳 G-173）。推測だけの禁忌は、記録の確度で受付とゲートが見る
                _check_held(p, where, label, cand, texts, (), errors, [] if held is None else held)
                continue
            quote = quotes.get(_norm(cand.get("quote")))
            if quote is None:
                errors.append("%s: quote は案の事実の引用のどれか（根拠の記録に結ぶ。根拠が案に無ければ候補にしない）" % where)
                continue
            extra = sorted(set().union(*(_digits(cand.get(t)) for t in texts)) - _digits(quote))
            if extra:
                errors.append("%s: 原文の引用に無い数字 %s がある（補わない）" % (where, "・".join(extra)))
            if _norm(quote) in views and label == "NgAction":
                errors.append("%s: 根拠が見立て（確度 推測）の記録だけの禁忌は作らない（推測だけで禁忌にしない）。"
                              "事実として残し、確かめてから禁忌の案にする" % where)
            elif _norm(quote) in views:
                warnings.append("%s: 根拠が見立て（確度 推測）の記録だけの推奨ケア。承認の前に、試してよい支え方か確かめる" % where)


def _check_new_fields(p, refs, errors, warnings, original=None, held=None):
    """計画 L-イ。新規の欄は、同じ案の事実の引用を根拠に指す。確度を持たせない。引用に無い数字・日付を足さない。"""
    quotes = {_norm(f.get("quote")): f.get("quote") for f in p.get("facts") or [] if isinstance(f.get("quote"), str)}
    views = {_norm(f.get("quote")) for f in p.get("facts") or [] if isinstance(f.get("quote"), str) and f.get("certainty") == "Inference"}
    enums = canon.load(SCHEMA)["enums"]
    for key, spec in NEW_FIELDS.items():
        if key in p and not isinstance(p[key], list):
            errors.append("%s: 一覧（[...]）で書く" % key)
            continue
        keys = {"quote", spec["required"], *spec["texts"], *spec["dates"], *spec.get("people", ())}
        for n, item in enumerate(p.get(key) or [], start=1):
            where = "%s %d" % (key, n)
            if not isinstance(item, dict):
                errors.append("%s: オブジェクトでなければならない" % where)
                continue
            for k in sorted(set(item) - keys - {"evidenceRecordId"}):
                note = ("確度は根拠の事実のものを引き継ぐ" if k == "certainty"
                        else "優先度は判断を含むので案に書かない" if k == "priority" else "直さずに止める")
                errors.append("%s: %s という項目は無い（%s）" % (where, k, note))
            on_held = "evidenceRecordId" in item  # 既にある記録を根拠にする（台帳 G-173）
            if on_held:
                quote = _check_held(p, where, spec["label"], item, (), spec["dates"], errors, [] if held is None else held)
            else:
                quote = quotes.get(_norm(item.get("quote")))
                if quote is None:
                    errors.append("%s: quote は案の事実の引用のどれか（根拠の記録に結ぶ。根拠が案に無ければ書かない）" % where)
            if quote is None:
                continue
            required = item.get(spec["required"])
            if not isinstance(required, str) or not required.strip():
                errors.append("%s: 必須の %s が無い" % (where, spec["required"]))
            elif "enum" in spec and required not in enums[spec["enum"]]:
                errors.append("%s: %s %r は %s（%s）のどれか（読み替えない）"
                              % (where, spec["required"], required, spec["enum"], "・".join(enums[spec["enum"]])))
            for t in spec["texts"]:
                if t in item and not isinstance(item[t], str):
                    errors.append("%s: %s は文字列（%r）" % (where, t, item[t]))
            extra = sorted(set().union(*(_digits(item.get(t)) for t in spec["texts"] if isinstance(item.get(t), str))) - _digits(quote))
            if extra:
                errors.append("%s: %s引用に無い数字 %s がある（補わない）" % (where, "指した" if on_held else "原文の", "・".join(extra)))
            for d in spec["dates"]:
                if d not in item:
                    continue
                fixed, why, note = date_from_quote(item[d], quote, None if on_held else original)
                if why:
                    errors.append("%s: %s %s" % (where, d, why))
                else:
                    item[d] = fixed
                    if note:
                        warnings.append("%s: %s は%s" % (where, d, note))
            for person in spec.get("people", ()):
                who = item.get(person)
                if person in item and not (ids.is_valid_id(who, "PER") or (isinstance(who, str) and who in refs)):
                    errors.append("%s: %s %r は既にいる人の ID（PER-…）か newPeople の ref（名前で結び付けない。本人は書かない）" % (where, person, who))
            if not on_held and _norm(quote) in views:
                warnings.append("%s: 根拠が見立て（確度 推測）の記録だけ。承認の前に、原文と見比べて確かめる" % where)


def _check_support_log(p, original, errors):
    """確認点 L-0 の決めごと 1〜5（正典 v0.13。SEMANTICS SEM-REC-04）。面接 1 回＝supportLog 1 件。"""
    log = p.get("supportLog")
    if log is None:
        return
    if not isinstance(log, dict):
        errors.append("supportLog: 面接 1 回に一つのオブジェクト（一覧にしない）")
        return
    for k in sorted(set(log) - SUPPORT_LOG_KEYS):
        note = "効果の判定は職員が行う。案に書かない" if k == "effectiveness" else "直さずに止める"
        errors.append("supportLog: %s という項目は無い（%s）" % (k, note))
    quotes = {_norm(f.get("quote")) for f in p.get("facts") or [] if isinstance(f.get("quote"), str)}
    if not isinstance(log.get("quote"), str) or not log["quote"].strip():
        errors.append("supportLog: 必須の quote が無い（接触の一文。案の事実の引用のどれか）")
    elif _norm(log["quote"]) not in quotes:
        errors.append("supportLog: quote は案の事実の引用のどれか（接触の一文を事実にして、その記録を根拠に結ぶ）")
    date = log.get("date")
    if date is None:
        errors.append("supportLog: 必須の date が無い（接触の日。YYYY-MM-DD）")
    else:
        try:
            ok = isinstance(date, str) and bool(FULL_DATE.match(date)) and bool(dt.date.fromisoformat(date))
        except ValueError:
            ok = False
        if not ok:
            errors.append("supportLog: date %r は実在する日（YYYY-MM-DD）でない（補わない）" % (date,))
    if not isinstance(log.get("situation"), str) or not log["situation"].strip():
        errors.append("supportLog: 必須の situation が無い（どこで・誰と。同席者は役割の名前で）")
    kinds = canon.load(SCHEMA)["enums"]["contactKind"]
    if "contactKind" in log and log["contactKind"] not in kinds:
        errors.append("supportLog: contactKind %r は %s のどれか（合わなければ書かない。読み替えない）"
                      % (log["contactKind"], "・".join(kinds)))
    extra = sorted(set().union(*(_digits(log.get(t)) for t in SUPPORT_LOG_TEXTS if isinstance(log.get(t), str))) - _digits(original))
    if extra:
        errors.append("supportLog: 原文に無い数字 %s がある（補わない）" % "・".join(extra))


def _check_handover(p, original, errors, warnings, person_id, previous, held=None):
    """交代の案（一件だけ）。返り値は、人を選ぶ窓が要るときの {kind, rank, name, handover}（要らなければ None）。
    通れば、changes[0] に読んだ中身（_handover）と、次の人（_successor。名札か ID か None）を置く。
    held は、既にある記録を根拠にするとき（evidenceRecordId）に、受付が読んだその記録（{"recordId", "quote", "certainty"}）。"""
    changes = p["changes"]
    where = "changes 1"
    if len(changes) != 1 or not isinstance(changes[0], dict):
        errors.append("changes: 交代の案（Handover）は一件だけで出す（失効の案と一緒にしない。一回に一つの交代）")
        return None
    others = sorted(k for k in set(p) & TOP_KEYS - HANDOVER_ALONG if _filled(p[k]) or k in ("involvements", "supportLog", "relations"))
    if others:
        errors.append("changes: 交代の案は、それだけで出す（一緒に書けるのは facts と、次の人が新しい人のときの newPeople だけ。%s は別の案で出す）"
                      % "・".join(others))
    c = changes[0]
    on_record = "evidenceRecordId" in c   # 承認済みの補足メモの記録を根拠に出し直す（2027-01-02 河原さん。台帳 G-184）
    if on_record and "quote" in c:
        errors.append("%s: evidenceRecordId を書くときは、quote を書かない（日付・順位・呼び方は、その記録の引用から受付が読む）" % where)
    for k in sorted(set(c) - (HANDOVER_HELD_KEYS | {"quote"} if on_record else HANDOVER_KEYS)):
        errors.append("%s: %s という項目は無い（交代の案に書くのは kind・quote と、次の人が新しい人のときの successor だけ。"
                      "人の ID・日付・順位は書かない。補足メモの一行から受付が読む）" % (where, k))
    if p.get("documentKind") != "OwnCaseRecord":
        errors.append("%s: 交代の案は、自分の記録（OwnCaseRecord）の案にだけ書ける。キーパーソンを決めるのは自分の事業所" % where)
    if on_record:
        rid = c.get("evidenceRecordId")
        if not ids.is_valid_id(rid, "REC"):
            errors.append("%s: %s（%r）" % (where, HELD_ID, rid))
            return None
        if not isinstance(held, dict) or held.get("recordId") != rid or not isinstance(held.get("quote"), str):
            errors.append("%s: 根拠の記録 %s を、受付が読めていない（受付が DB を読んでから渡す）" % (where, rid))
            return None
        quote, certainty = held["quote"], held.get("certainty")
    else:
        quote = c.get("quote")
        facts = {_norm(f.get("quote")): f for f in p.get("facts") or [] if isinstance(f, dict) and isinstance(f.get("quote"), str)}
        fact = facts.get(_norm(quote)) if isinstance(quote, str) else None
        if fact is None:
            errors.append("%s: quote は案の事実の引用のどれか（補足メモの一行を事実にして、その記録を根拠に結ぶ）" % where)
            return None
        certainty = fact.get("certainty")
    if certainty == "Inference":
        errors.append("%s: 根拠が推測（見立て）だけ。交代は、希望や推測では書かない" % where)
    forms = "「%s」か「%s」" % (HANDOVER_FORM, END_FORM)
    h = handover_of(quote)
    if h is None:
        if on_record:   # 理由の文に、記録の引用を入れない（ID だけ）
            errors.append("%s: %s。職員に、補足メモの一行を原文にして出し直してもらう" % (where, HANDOVER_HELD_MEMO % c["evidenceRecordId"]))
        elif _norm(quote).startswith(HANDOVER_HEADS):
            errors.append("%s: 補足メモの書き方が違う。職員に、一行を %s の形で書き直してもらう（Claude が書き直さない）" % (where, forms))
        else:
            errors.append("%s: 交代を案に書けるのは、職員が原文に足した補足メモの一行（%s）があるときだけ。原文の事実からは書かない。"
                          "職員に、補足メモの一行を足してもらう（Claude が足さない）" % (where, forms))
        return None
    if h["day"] is None:
        errors.append("%s: 日付の年・月・日がそろっていない（または、実在しない日）。職員に日を尋ね、補足メモに書いてもらう"
                      "（Claude が日を決めない）" % where)
    if h["rank"] < 1:
        errors.append("%s: 順位は 1 以上の数" % where)
    if not on_record and not _is_own_line(quote, original):
        errors.append("%s: 補足メモは、原文の一行がそれだけであること（前後にほかの文があると、打ち消しや昔の話のことがある）。"
                      "職員に、一行をそれだけにして書き直してもらう" % where)
    names = {w for ws in semantics.relation_words().values() for w in ws}
    for side, who in (("前の人", h["prev"]), ("次の人", h["next"])):
        if who is not None and who not in names and who != EXISTING_NAME:
            errors.append("%s: 補足メモの%sの呼び方は、続柄の語の一覧（SEMANTICS SEM-REC-06）にある語ちょうど一つだけか、「%s」"
                          "（ほかの字を足さない）。職員に書き直してもらう" % (where, side, EXISTING_NAME))
    people = [x for x in p.get("newPeople") or [] if isinstance(x, dict)]
    successor, needs = c.get("successor"), None
    if h["form"] == "End":
        if successor is not None or people:
            errors.append("%s: 終わりだけの案（キーパーソンの終わり）には、次の人を書かない（successor も newPeople も書かない）" % where)
    elif successor is not None:
        person = next((x for x in people if x.get("ref") == successor), None)
        if person is None or len(people) != 1:
            errors.append("%s: successor は、newPeople の名札（次の人が新しい人のとき。newPeople に書けるのは、その一人だけ）" % where)
        elif h["next"] == EXISTING_NAME:
            errors.append("%s: 補足メモの次の人が「%s」なのに、新しい人（newPeople）を書いている。既にいる人は、職員が窓で選ぶ"
                          "（successor と newPeople を書かない）" % (where, EXISTING_NAME))
        else:
            rels = _relations_of(person) or []
            if any(r.get("kind") == "KeyPerson" for r in rels):
                errors.append("%s: 次の人の relation に KeyPerson を書かない（キーパーソンの続柄は、交代の案が作る）" % where)
            kin = [r for r in rels if r.get("kind") != "KeyPerson"]
            if not kin:
                errors.append("%s: 次の人にする新しい人には、続柄（姉・母など）を書く（その人がだれかを照らすため）" % where)
            elif h["next"] in names:
                problem = _name_problem(p, h["next"], kin, person)
                if problem:
                    errors.append("%s: %s" % (where, problem))
    else:
        if people:
            errors.append("%s: 新しい人（newPeople）を次の人にするときは、successor にその名札を書く。"
                          "次の人が既にいる人なら、newPeople を書かない（職員が窓で選ぶ）" % where)
        elif person_id is None:
            needs = {"kind": "KeyPerson", "rank": h["rank"], "name": h["next"], "handover": True}
            errors.append("%s。交代の次の人は、受付が Mac に出す窓で職員が選ぶ（choose_person）" % PERSON_CHOICE_ERROR)
        elif not ids.is_valid_id(person_id, "PER"):
            errors.append("%s: 職員が選んだ人は、人の ID（PER-…）でなければならない" % where)
        else:
            successor = person_id
    if previous is None or not ids.is_valid_id(previous.get("personId"), "PER"):
        if needs is None:
            errors.append("%s: %s" % (where, NO_PREVIOUS))
    elif successor == previous["personId"]:
        errors.append("%s: 前の人と次の人が同じ人。交代にならない。何も書いていない" % where)
    c["_handover"], c["_successor"] = h, successor
    c["_certainty"] = certainty
    return needs


def check(proposal, original, actor_staff_id, request_id, provider_org_id=None, estimate=None, searched_name=None,
          existing_person_id=None, held_certainty=None, previous=None, held_handover=None):
    """返り値 {"ok", "errors", "warnings", "request"}。止めるときは request が None。
    held_handover は、交代の案が既にある記録を根拠にするとき、受付が読んだその記録（{"recordId", "quote", "certainty"}）。
    provider_org_id は、職員が候補から選んだ提供元の機関 ID（情報提供の書面のとき）。選んでいなければ needsProviderChoice を返す。
    existing_person_id は、職員が窓で選んだ既にいる人の ID（relations の案と、交代の次の人）。選んでいなければ needsPersonChoice を返す。
    previous は、交代の案の前の人（{"personId"}。受付が、順位で決まる一本を DB から読んで渡す）。
    held_certainty は、既にある記録を根拠にする続柄のとき、受付が読んだ記録の確度（{REC-…: 確度}）。
    searched_name は、職員が受付の窓に打って候補を引いた呼び名（あるときだけ。受付が渡す。案には書けない）。提供元の線
    （PROVIDED_BY）に、原文の名前（nameInDocument。案の providerName のまま）と並べて残す（正典 v0.15。SEM-REC-07）。"""
    p = copy.deepcopy(proposal)
    errors, warnings = [], []
    held_only = _held_only(p)  # 既にある記録を根拠にする失効の案だけなら、事実も原文も要らない（原文は出し直させない）
    if _is_withdraw(p):  # 取り消しの案（正典 v0.17）は、原文も事実も要らない
        errors = _check_withdraw(p, original)
        return {"ok": not errors, "errors": errors, "warnings": [], "notes": [],
                "request": None if errors else _withdraw_request(p, actor_staff_id, request_id)}
    if not isinstance(p, dict) or not isinstance(original, str) or (not original.strip() and not held_only):
        errors = ["案はオブジェクト、原文は空でない文字列"]
        changes = p.get("changes") if isinstance(p, dict) else None
        for n, c in enumerate(changes if isinstance(changes, list) else [], start=1):  # 種類の書き間違いは、ここで名指しする
            if isinstance(c, dict) and c.get("kind") == "Handover" and "evidenceRecordId" in c:
                errors.append("changes %d: %s（%r）" % (n, HELD_ID, c.get("evidenceRecordId")))
            elif isinstance(c, dict) and c.get("kind") == "Handover":
                errors.append("changes %d: kind が Handover（交代）の案には、原文（職員の補足メモの一行）と、それを引用した事実が要る" % n)
            elif isinstance(c, dict) and c.get("kind") not in CHANGE_KINDS:
                errors.append("changes %d: kind は Expire（失効）か Withdraw（取り消し）（%r）" % (n, c.get("kind")))
        return {"ok": False, "errors": errors, "warnings": [], "request": None}
    for k in sorted(set(p) - TOP_KEYS):
        if k == "providerOrgId":
            errors.append("案に機関 ID（providerOrgId）を書かない。原文の名前（providerName）を書き、候補から職員が選ぶ（N-24）")
        else:
            errors.append("案に %s という項目は無い（直さずに止める）" % k)
    refs = set()
    for person in p.get("newPeople") or []:
        for k in sorted(set(person) - PERSON_KEYS):
            errors.append("newPeople に %s という項目は無い（直さずに止める）" % k)
        ref = person.get("ref")
        if not isinstance(ref, str) or not REF.match(ref):
            errors.append("newPeople の ref %r は使えない：%s" % (ref, REF_RULE))
        elif RESERVED_REF.match(ref):
            errors.append("newPeople の ref %r は点検が使う名札なので使えない：別の名札にする（%s）" % (ref, REF_RULE))
        elif ref in refs:
            errors.append("newPeople の ref %r が重複している：一人に一つの名札にする" % ref)
        refs.add(ref)
    kind = p.get("documentKind")
    if kind not in DOC_KINDS:
        errors.append("documentKind は %s のどれか（%r）" % ("／".join(DOC_KINDS), kind))
    name = p.get("providerName")
    needs_choice = None
    if kind == "ProvisionDocument":
        if not isinstance(name, str) or not name.strip():
            errors.append("情報提供の書面には、原文の提供元の名前（providerName）が要る")
        elif not _in_original(name, original):
            errors.append("提供元の名前が原文に無い（%s）" % name[:30])
        if provider_org_id is None:
            needs_choice = name
            errors.append("提供元の機関が未確定。候補（org_candidates.by_name）から職員が選び、provider_org_id で渡す")
        elif not ids.is_valid_org_id(provider_org_id):
            errors.append("職員が選んだ提供元は機関 ID（ORG-…）でなければならない（%r）" % (provider_org_id,))
    if kind == "OwnCaseRecord" and (name is not None or provider_org_id is not None):
        errors.append("自分の記録に提供元（providerName・provider_org_id）を書かない")
    if searched_name is not None and (kind != "ProvisionDocument" or not isinstance(searched_name, str) or not searched_name.strip()):
        errors.append("呼び名（searched_name）は、情報提供の書面で、職員が窓に打ったときだけ渡す")
    if not ids.is_valid_id(p.get("clientId"), "CLI"):
        errors.append("clientId は既にいる本人の ID（CLI-…）")
    facts = p.get("facts") or []
    enums = canon.load(SCHEMA)["enums"]
    if not facts and not held_only:
        errors.append("事実（facts）が無い")
    for n, f in enumerate(facts, start=1):
        where = "事実 %d" % n
        for k in sorted(set(f) - FACT_KEYS):
            errors.append("%s: %s という項目は無い（直さずに止める）" % (where, k))
        quote = f.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append("%s: 原文の該当箇所（引用 quote）が要る" % where)
            continue
        if not _in_original(quote, original):
            errors.append("%s: 引用が原文に無い（%s）" % (where, quote[:30]))
            continue
        text = f.get("text")
        if text is not None and _norm(text) != _norm(quote):
            extra = sorted(_digits(text) - _digits(quote))
            if extra:
                errors.append("%s: 本文に原文の引用に無い数字 %s がある（補わない）" % (where, "・".join(extra)))
            else:
                warnings.append("%s: 本文は引用の言い換え。承認の前に原文と見比べる" % where)
        told = f.get("toldBy")
        if told is not None and not (told == "client" or ids.is_valid_id(told, "PER") or told in refs):
            errors.append("%s: toldBy の %r は既にいる人の ID（PER-…）・newPeople の ref・client のどれでもない（名前で結び付けない）" % (where, told))
        if "informantKind" not in f and f.get("certainty") == "Inference":
            errors.append("%s: 見立て（確度 推測）には、もとになった情報源を informantKind に書く（本人の話なら Self、"
                          "家族の話なら Family、近隣・知人の話なら Neighbor、職員の観察なら Agency、記録だけなら DocumentOnly）" % where)
        for key, enum in (("recordKind", "recordKind"), ("informantKind", "informantKind")):
            if key not in f:
                if not (key == "informantKind" and f.get("certainty") == "Inference"):
                    errors.append("%s: 必須の %s が無い（%s のどれか）" % (where, key, "・".join(enums[enum])))
            elif f[key] not in enums[enum]:
                errors.append("%s: %s %r は %s のどれか（読み替えない）" % (where, key, f[key], "・".join(enums[enum])))
        if kind == "ProvisionDocument" and f.get("informantKind") in enums["informantKind"] and f["informantKind"] != "DocumentOnly":
            errors.append("%s: 書面の事実の情報源は DocumentOnly（書面を読んだだけ。提供元の機関は、職員が選んで結ぶ）。%s は書けない"
                          "（SEM-REC-07）" % (where, f["informantKind"]))
        marked = mark_of(quote, original)
        if marked is None:
            errors.append("%s: 原文の印を読めない（知らない印）。推測で読み替えない" % where)
            continue
        if kind == "ProvisionDocument":
            if f.get("providerCertainty") != marked:
                errors.append("%s: 提供元の確度 %r が原文の印（%s）と違う（格上げも格下げもしない）" % (where, f.get("providerCertainty"), marked))
            want = receiver_certainty(marked)
            if f.get("certainty") != want:
                errors.append("%s: 受けた側の確度は %s（他の機関からの情報。%r は書けない）" % (where, want, f.get("certainty")))
        else:
            if "providerCertainty" in f:
                errors.append("%s: 自分の記録に提供元の確度を書かない" % where)
            want_kind = VIEW_RECORD_KIND.get(f.get("informantKind"))
            if f.get("certainty") == "Inference" and want_kind and f.get("recordKind") != want_kind:
                errors.append("%s: 見立て（確度 推測）の記録の種類は、もとになった情報に合わせる（Self・Family・Neighbor なら Interview、"
                              "Agency なら Observation、DocumentOnly なら Document）。informantKind %s なら recordKind は %s（%r は書けない）"
                              % (where, f["informantKind"], want_kind, f.get("recordKind")))
            if f.get("certainty") != marked:
                errors.append("%s: 確度 %r が原文の印（%s）と違う（格上げも格下げもしない）" % (where, f.get("certainty"), marked))
    held_involvements = []
    _check_involvements(p, estimate, errors, warnings, original, held_certainty, held_involvements)
    held_facts = []  # 既にある記録を根拠にする事実（台帳 G-173）。受付が、記録の引用・日付と照らす
    _check_new_fields(p, refs, errors, warnings, original, held_facts)
    _check_candidates(p, errors, warnings, held_facts)
    _check_support_log(p, original, errors)
    held_new = []
    _check_relations(p, errors, original, warnings, held_certainty, held_new)
    handover = is_handover(p)
    needs_person, held_relations = _check_existing_relations(p, original, errors, warnings, None if handover else existing_person_id,
                                                             held_certainty)
    if handover:
        needs_person, held = _check_handover(p, original, errors, warnings, existing_person_id, previous, held_handover), []
    else:
        held = _check_changes(p, original, errors, warnings)
    used = {f.get("toldBy") for f in facts} | {inv.get("concerns") for inv in p.get("involvements") or [] if isinstance(inv, dict)}
    used |= {x.get("ref") for x in p.get("newPeople") or [] if isinstance(x, dict) and "relation" in x}  # SEM-REC-04：続柄でも結ばれる
    for ref in sorted(r for r in refs if isinstance(r, str) and r not in used):  # N-46 #10。確認点 L-0 の決めごと 10 で止める形に
        errors.append("newPeople の %s は、どの事実の toldBy にも、どの関わりの concerns にも使われていない"
                      "（根拠の記録にも本人にも結ばれない人になる）。どの事実の toldBy か関わりの concerns に書くか、案から外す" % ref)
    notes = list((estimate or {}).get("notes", [])) if p.get("involvements") else []
    if errors:
        out = {"ok": False, "errors": errors, "warnings": warnings, "request": None, "notes": notes}
        if needs_choice is not None:
            out["needsProviderChoice"] = needs_choice
        if handover and needs_person is not None and previous is None:   # 前の人も読めていない：窓の前に、受付が読む
            out["errors"] = errors = [e for e in errors if e.startswith(PERSON_CHOICE_ERROR)] or errors
        if needs_person is not None and existing_person_id is None and all(e.startswith(PERSON_CHOICE_ERROR) for e in errors):
            out["needsPersonChoice"] = needs_person
        return out
    out = {"ok": True, "errors": [], "warnings": warnings, "notes": notes,
           "request": _request(p, original, actor_staff_id, request_id, provider_org_id, estimate, searched_name,
                               existing_person_id, held_certainty, previous)}
    if handover:
        h = p["changes"][0]["_handover"]
        out["handover"] = {"form": h["form"], "rank": h["rank"], "until": h["until"], "since": h["since"]}
        return out
    if held_new or held_relations:
        out["heldRelations"] = held_new + held_relations
    if held_involvements:
        out["heldInvolvements"] = held_involvements
    if p.get("changes"):
        out["changes"] = held  # 既にある記録を根拠にする失効の案。受付が、記録の引用・日付と照らす
    if held_facts:
        out["heldFacts"] = [{k: v for k, v in h.items() if k != "_from"} for h in held_facts]
    return out


def document_hash(original):
    """原本の指紋（documentHash）。原文だけから作る。"""
    return hashlib.sha256(original.encode("utf-8")).hexdigest()


def _evidence_end(item, fact_refs):
    """根拠の線の先：既にある記録（evidenceRecordId）か、同じ案の新しい記録。"""
    if item.get("evidenceRecordId"):
        return {"label": "Record", "id": item["evidenceRecordId"]}
    return fact_refs[_norm(item["quote"])]


def _request(p, original, actor_staff_id, request_id, provider_org_id, estimate=None, searched_name=None,
             existing_person_id=None, held_certainty=None, previous=None):
    doc_hash = document_hash(original)
    client = {"label": "Client", "id": p["clientId"]}
    staff = {"label": "Staff", "id": actor_staff_id}
    nodes, rels = [], []
    if p["documentKind"] == "ProvisionDocument":
        nodes.append({"ref": "provider", "label": "Organization", "origin": "Human", "properties": {"orgId": provider_org_id}})
    for person in p.get("newPeople") or []:
        nodes.append({"ref": person["ref"], "label": "Person", "origin": "AiExtracted",
                      "properties": {k: v for k, v in person.items() if k not in ("ref", "relation")}})
    facts = p.get("facts") or []  # 既にある記録を根拠にする失効の案だけのときは、facts の欄が無くてよい（台帳 G-168）
    for n, f in enumerate(facts, start=1):
        ref = "fact-%d" % n
        props = {"kind": f.get("recordKind"), "text": f.get("text") or f["quote"], "quote": f["quote"],
                 "certainty": f.get("certainty"), "informantKind": f.get("informantKind"), "documentHash": doc_hash}
        for k in ("aboutDate", "heardOn"):
            if f.get(k):
                props[k] = f[k]
        if p["documentKind"] == "ProvisionDocument":
            props["providerCertainty"] = f.get("providerCertainty")
            if p.get("receivedOn"):
                props["receivedOn"] = p["receivedOn"]
            line = {"nameInDocument": p["providerName"]}  # 原文にあることを確かめた文字のまま（正典 v0.15）
            if searched_name is not None:
                line["searchedName"] = searched_name
            rels.append({"type": "PROVIDED_BY", "from": ref, "to": "provider", "properties": line})
        nodes.append({"ref": ref, "label": "Record", "origin": "AiExtracted", "properties": props})
        rels.append({"type": "ABOUT", "from": ref, "to": client})
        rels.append({"type": "AUTHORED_BY", "from": ref, "to": staff})
        told = f.get("toldBy")
        if told == "client":
            rels.append({"type": "TOLD_BY", "from": ref, "to": client})
        elif told:
            rels.append({"type": "TOLD_BY", "from": ref, "to": {"label": "Person", "id": told} if told.startswith("PER-") else told})
    fact_refs = {_norm(f["quote"]): "fact-%d" % n for n, f in enumerate(facts, start=1)}
    for person in p.get("newPeople") or []:  # 続柄は根拠の記録の確度を写す。強くしない（SEM-REC-06）。状態はゲートが Pending にする
        for rel in _relations_of(person) or []:   # 続柄一つと、キーパーソン一つまで（台帳 G-180）
            if rel.get("evidenceRecordId"):  # 既にある記録を根拠にする（台帳 G-182）。確度は、受付が読んだ記録から写す
                evidence, certainty = rel["evidenceRecordId"], held_certainty[rel["evidenceRecordId"]]
            else:
                evidence = fact_refs[_norm(rel["quote"])]
                certainty = next(n for n in nodes if n["ref"] == evidence)["properties"]["certainty"]
            props = {"kind": rel["kind"], "certainty": certainty, "evidenceRecordIds": [evidence]}
            if rel["kind"] == "KeyPerson":
                props["rank"] = rel["rank"]
            rels.append({"type": "RELATED_TO", "from": person["ref"], "to": client, "properties": props})
    for rel in p.get("relations") or []:  # 既にいる人に足す続柄（台帳 G-182）。線に AI 由来の印を付け、ゲートが未確定で入れる
        if rel.get("evidenceRecordId"):
            props = {"kind": rel["kind"], "certainty": (held_certainty or {}).get(rel["evidenceRecordId"]),
                     "evidenceRecordIds": [rel["evidenceRecordId"]]}
        else:
            evidence = fact_refs[_norm(rel["quote"])]
            props = {"kind": rel["kind"], "certainty": next(n for n in nodes if n["ref"] == evidence)["properties"]["certainty"],
                     "evidenceRecordIds": [evidence]}
        if rel["kind"] == "KeyPerson":
            props["rank"] = rel["rank"]
        if rel.get("evidenceRecordId"):
            props["status"] = "Pending"
        rels.append({"type": "RELATED_TO", "from": {"label": "Person", "id": existing_person_id}, "to": client,
                     "properties": props, "origin": "AiExtracted"})
    orgs = {provider_org_id: "provider"} if p["documentKind"] == "ProvisionDocument" else {}
    for n, inv in enumerate(p.get("involvements") or [], start=1):
        ref = "involvement-%d" % n
        nodes.append({"ref": ref, "label": "Involvement", "origin": "AiExtracted",
                      "properties": {"kind": inv["kind"], "howEnded": "Unknown", "certainty": "Inference"}})
        if inv.get("guardianshipType"):  # 任意後見（効力前）。原文に書かれた契約で、推定ではない。受任者が原文に無ければ結ばない
            nodes[-1]["properties"]["guardianshipType"] = inv["guardianshipType"]
        if inv.get("orgName") or inv["kind"] == "Guardianship":  # 原文に書かれた関わりは根拠の記録の確度を写す。強くしない（SEM-REC-05）
            if inv.get("evidenceRecordId"):
                nodes[-1]["properties"]["certainty"] = held_certainty[inv["evidenceRecordId"]]
            else:
                evidence = next(n for n in nodes if n["ref"] == fact_refs[_norm(inv["quote"])])
                nodes[-1]["properties"]["certainty"] = evidence["properties"]["certainty"]
            if inv.get("orgName") and inv.get("howEnded") == "Ongoing":
                nodes[-1]["properties"]["howEnded"] = "Ongoing"
            if inv.get("orgName") and inv.get("endDate"):
                nodes[-1]["properties"]["endDate"] = inv["endDate"]
                if inv.get("_note"):
                    nodes[-1]["properties"]["note"] = "終了予定日：" + inv["_note"]
        if inv.get("serviceTypeName"):
            nodes[-1]["properties"]["serviceTypeName"] = inv["serviceTypeName"].strip()
        target = inv.get("concerns")
        rels.append({"type": "CONCERNS", "from": ref,
                     "to": client if target is None else {"label": "Person", "id": target} if target.startswith("PER-") else target})
        rels.append({"type": "EVIDENCED_BY", "from": ref, "to": _evidence_end(inv, fact_refs)})
        if inv.get("orgId"):
            basis = INFERENCE_BASIS.get((estimate or {}).get("basis"))
            if basis:
                nodes[-1]["properties"]["inferenceBasis"] = basis
            if inv["orgId"] not in orgs:
                orgs[inv["orgId"]] = "estimated-org-%d" % n
                nodes.append({"ref": orgs[inv["orgId"]], "label": "Organization", "origin": "AiExtracted",
                              "properties": {"orgId": inv["orgId"]}})
            rels.append({"type": "HAS_INVOLVEMENT", "from": orgs[inv["orgId"]], "to": ref})
    for key, (label, rel, _, _) in CANDIDATES.items():
        for n, cand in enumerate(p.get(key) or [], start=1):
            ref = "%s-%d" % (label[0].lower() + label[1:], n)
            nodes.append({"ref": ref, "label": label, "origin": "AiExtracted",
                          "properties": {k: v for k, v in cand.items() if k not in ("quote", "evidenceRecordId")}})
            rels.append({"type": rel, "from": client, "to": ref})
            rels.append({"type": "EVIDENCED_BY", "from": ref, "to": _evidence_end(cand, fact_refs)})
    for key, spec in NEW_FIELDS.items():
        label, (tie, from_client) = spec["label"], spec["tie"]
        for n, item in enumerate(p.get(key) or [], start=1):
            ref = "%s-%d" % (label[0].lower() + label[1:], n)
            nodes.append({"ref": ref, "label": label, "origin": "AiExtracted",
                          "properties": {k: v for k, v in item.items() if k not in ("quote", "evidenceRecordId", *spec.get("people", ()))}})
            rels.append({"type": tie, "from": client, "to": ref} if from_client else {"type": tie, "from": ref, "to": client})
            rels.append({"type": "EVIDENCED_BY", "from": ref, "to": _evidence_end(item, fact_refs)})
            who = item.get("performedBy")
            if who:
                rels.append({"type": "PERFORMS", "from": {"label": "Person", "id": who} if who.startswith("PER-") else who, "to": ref})
    log = p.get("supportLog")
    if log is not None:
        nodes.append({"ref": "support-log", "label": "SupportLog", "origin": "AiExtracted",
                      "properties": {k: v for k, v in log.items() if k != "quote"}})
        rels.append({"type": "ABOUT", "from": "support-log", "to": client})
        rels.append({"type": "AUTHORED_BY", "from": "support-log", "to": staff})
        rels.append({"type": "EVIDENCED_BY", "from": "support-log", "to": fact_refs[_norm(log["quote"])]})
    if is_handover(p):  # 交代の案（正典 v0.18）。前の人の続柄は変えず、変更の案と、次の人の未確定の続柄を作る（承認で一組に当てる）
        c = p["changes"][0]
        h, successor = c["_handover"], c["_successor"]
        rid = c.get("evidenceRecordId")   # 既にある記録を根拠にする（台帳 G-184）。新しい記録は作らない
        evidence = {"label": "Record", "id": rid} if rid else fact_refs[_norm(c["quote"])]
        payload = {"kind": "KeyPerson", "rank": h["rank"], "until": h["until"]}
        if successor is not None:
            payload["successorPersonId"] = successor
        nodes.append({"ref": "change-1", "label": "ChangeProposal", "origin": "AiExtracted",
                      "properties": {"kind": "Handover", "targetLabel": "Person", "targetId": previous["personId"],
                                     "payload": json.dumps(payload, separators=(",", ":"))}})
        rels.append({"type": "ABOUT", "from": "change-1", "to": client})
        rels.append({"type": "TARGETS", "from": "change-1", "to": {"label": "Person", "id": previous["personId"]}})
        rels.append({"type": "EVIDENCED_BY", "from": "change-1", "to": evidence})
        if successor is not None:
            certainty = c["_certainty"] if rid else next(n for n in nodes if n["ref"] == evidence)["properties"]["certainty"]
            line = {"type": "RELATED_TO", "from": {"label": "Person", "id": successor} if successor.startswith("PER-") else successor,
                    "to": client, "properties": {"kind": "KeyPerson", "rank": h["rank"], "since": h["since"], "certainty": certainty,
                                                 "evidenceRecordIds": [rid or evidence]}}
            if successor.startswith("PER-"):
                line["origin"] = "AiExtracted"
            rels.append(line)
        return {"requestId": request_id, "actorStaffId": actor_staff_id, "nodes": nodes, "relationships": rels}
    for n, c in enumerate(p.get("changes") or [], start=1):  # 失効の案（正典 v0.16）。対象は変えず、変更の案だけを作る
        ref = "change-%d" % n
        nodes.append({"ref": ref, "label": "ChangeProposal", "origin": "AiExtracted",
                      "properties": {"kind": "Expire", "targetLabel": CHANGE_TARGET_BY_PREFIX[c["targetId"][:3]], "targetId": c["targetId"],
                                     "payload": '{"validTo":"%s"}' % c["validTo"]}})
        rels.append({"type": "ABOUT", "from": ref, "to": client})
        rels.append({"type": "TARGETS", "from": ref, "to": {"label": nodes[-1]["properties"]["targetLabel"], "id": c["targetId"]}})
        rels.append({"type": "EVIDENCED_BY", "from": ref,
                     "to": {"label": "Record", "id": c["evidenceRecordId"]} if c.get("evidenceRecordId") else fact_refs[_norm(c["quote"])]})
    return {"requestId": request_id, "actorStaffId": actor_staff_id, "nodes": nodes, "relationships": rels}
