---
name: narrative-extractor
description: 母親・支援者の語り（ナラティブ）、自分の面談・面接記録、他の機関からの情報提供の書面から、nest-support の「書き込みの案」（JSON）を作り、対象の仮名を職員に復唱して確かめてから、書き込み受付（MCP nest-gate の submit_proposal）に出すスキル。Claude は DB に直接書かない（書くのはゲートで、未確定で入る）。「テキストから抽出」「情報を抽出して」「ナラティブから登録」「この文章を構造化して」「データベースに登録して」「面談記録を入力」「面接記録を入力」「聞き取り内容を登録」などの発言時、および .docx/.xlsx/.pdf/.txt ファイル添付時に使う。
---

# narrative-extractor：語りから書き込みの案（JSON）を作り、書き込み受付に出す

## 概要

語り・面談記録・面接記録・情報提供の書面から**書き込みの案（JSON）を作り**、職員の確かめを経て**書き込み受付（MCP `nest-gate` の `submit_proposal`）に出す**スキル（計画 N-25、段階 L の L-1。ADR-001 D6、ADR-002 D1・D2）。

- **Claude は DB に書かない。** 書くのはゲート（`nest/gate/intake.py` → `validate.py` → `write.py`）だけで、書き込み受付がゲートに渡す。このスキルから Cypher を流さない
- 書き込み受付は、案を原文と突き合わせる（入口の点検）。原文に無い引用、引用に無い数字、原文の印と違う確度、型に無い項目は、直さずに止まる
- 通った案は、ゲートが AI 由来として **未確定（Pending）** で書き、職員が引用を見て一件ずつ承認する（D9）
- 外部の API は使わない。案を作るのは Claude 自身

## 守ること

1. **原文に無いことを書かない。** 推し量らない。分からない項目は書かない（null で埋めない）
2. **引用（`quote`）は原文からそのまま写す。** 空白・改行の違いだけは点検が無視する。言い換えは `text` に書いてよいが、引用に無い数字（日付・回数・金額・年齢・体重など）を足さない
3. **確度は原文の印で決める。** 引用の直後（同じ行）の【…】を読む：【確認済み】→ `Confirmed`、【本人の話】→ `SelfReport`、【伝聞】【未確認】→ `Hearsay`、【推測】→ `Inference`。印が無ければ `Unspecified`。重なったら弱いほう。上げも下げもしない。**印は、そのすぐ前で終わる引用だけに掛かる**（SEMANTICS SEM-ENUM-02）。同じ行の前の文を別の事実にしたら、その事実には印が無いので `Unspecified` と書く（入口はそれで止まらない）。例：「母から電話。本人は最近よく眠れているとのこと。【伝聞】」なら、「母から電話。」は `Unspecified`、「本人は最近よく眠れているとのこと。」は `Hearsay`
4. **人を名前で結び付けない。** 既にいる人は ID（`PER-…`）、案の中の新しい人は名札（`ref`）、本人は `client` で指す。名前の似た人を同じ人と決めない（D8）
   - 名札は英小文字で始め、英字・数字・ハイフンだけ（例：`mother`・`supportWorker`・`sister-2`）。一人に一つ。点検が使う名札（`client`・`provider`・`support-log`・`fact-1` のような「種類-番号」）は使わない
5. **語りの中の人は役割の名前で書く**（母・主治医・担当の相談員）。新しい人の名札にも実名を入れない（SEMANTICS SEM-REC-01。台帳 G-42）
6. **年のない日付に年を足さない。** 「10月2日」は引用のまま残し、`aboutDate` には年まで原文にあるときだけ書く
7. **機関 ID を書かない。** 書面の提供元は原文の名前（`providerName`）だけを書く。職員が候補から選ぶ（N-24）。「区役所の窓口で」のような名前の無い言及は `involvements` に書き、機関は担当機関の推定の候補からだけ選ぶ（N-24a）
   - 関わりの引用に機関の名前（呼び名を含む。例：「つばさ」）が書かれていれば、その関わりの `orgName` に引用のとおりに写す（引用に無い名前は止まる）。サービスの種類（例：生活介護）が原文に書かれていれば `serviceTypeName` に写す。機関 ID は書かない。結ぶ機関は、返事の候補から職員が選ぶ（手順 6）
   - `orgName` のある関わりで、原文から今も続いていると読めるとき（「通っている」「利用している」など）だけ `howEnded` に `Ongoing` を書く。読めなければ書かない（推し量って書かない。`Unknown` で入る）。`orgName` の無い関わりには書かない。原文に、もうやめた・通っていないとある終わった関わりは、今は `involvements` に書けない（止まる）。事実として `facts` に残すだけにする
8. **本人の `clientId` は書かない。** 本人は仮名（`C-……`）で指し、書き込み受付が仮名から入れる。clientId は書かない（別の本人の ID が書いてあると止まる）
9. **事実ごとに `recordKind` と `informantKind` を必ず書く**（正典の値だけ。日本語や別の値に読み替えない）
   - 接触そのものを述べる一文（記録者がしたこと・見たこと。例：「自宅を訪問。母と本人に会う。」「姉から電話。」「事業所の生活支援員から電話で聞き取りました。」「〜に電話し、様子を聞いた」）は `Observation`。相手が語った中身（例：「本人は週五日、休まず通っているとのこと。」「母は『夜に薬を出し忘れた』と話した。」）は `Interview`。「聞き取りました」と書いてあっても、聞いたという行為を述べるだけの一文は `Observation` にする
10. **見立て**（記録者自身の受け取り方・推測。原文の【推測】の一文）は、値を足さずに書く（SEMANTICS SEM-REC-04）：`certainty: Inference`、`informantKind` はその見立てのもとになった情報源（本人の話から `Self`、家族の話から `Family`、職員が自分で見たことから `Agency`、記録だけから `DocumentOnly`）。`toldBy` は書かない（誰かが言ったことではない）。`recordKind` はもとになった情報に合わせる：`Self`・`Family`・`Neighbor` なら `Interview`、`Agency`（記録者の観察）なら `Observation`、`DocumentOnly` なら `Document`（見立てであることは `Inference` が表すので、記録の種類に見立ての意味を持たせない。合わなければ入口の点検が止める）。根拠が見立てだけの禁忌の候補は作らない（止まる）。推奨ケアの候補は作れるが注意が付く
11. **面接記録**（訪問・来所・電話・同行・会議・文書のやり取り）は、面接 1 回を `supportLog` 一つにし、聞いた事実・見たことは事実ごとに `facts` に分ける（SEM-REC-04）。`supportLog` の `quote` は接触の一文の事実の引用。同席者は `situation` に役割の名前で書く。次の調整は `nextAction` に置き、事実にしない。`effectiveness` は書かない（効果の判定は職員）。`supportLog` の本文に原文に無い数字を足さない
12. **新しい人（`newPeople`）は、どれかの事実の `toldBy` か関わりの `concerns` か、続柄（`relation`）に使う。** どこにも使わない人は案に入れない（止まる）
13. **続柄**（新しい人と本人との続柄。SEMANTICS SEM-REC-06）：原文に続柄が書いてあるときだけ、`newPeople` の人に `relation: {"kind", "quote"}` を書く。推し量らない。`quote` はその続柄が読める事実の引用。確度は書かない（根拠の記録から写す）。書ける値は親族の 8 つ（`Parent`・`Child`・`Spouse`・`Partner`・`Sibling`・`Grandparent`・`Grandchild`・`OtherRelative`）と `PrimaryDoctor`・`Neighbor`。`PrimaryDoctor` は個人の主治医として人を作るときだけ（医療機関の医師は、関わりと機関の側で持つ）。`KeyPerson`・`Helper`・`OtherSupporter` は書かない（判断や役割の評価を含む。`KeyPerson` は職員が決める。書くと止まる）。入口の点検が原文の続柄の語を確かめ、合わなければ止まる。止まったら理由をそのまま示す：続柄を書かない案で出し直せる（その人は本人と結ばれないので、後で結ぶ必要がある）。機関の職員（事業所の生活支援員など）には書ける続柄が無い
14. **手帳・受給者証・診断・本人の希望・親の役割・年金や手当・生活歴**は、それぞれの欄（下の「案の形」）に書く。どれも、まず事実（`facts`）として引用で残し、欄の `quote` にその事実の引用をそのまま書く。確度は書かない。引用に無い数字を足さない。未確定で入り、承認は一つずつ
15. **日付は、引用に年月日が「日」までひと続きで書かれているときだけ書く**（`YYYY-MM-DD`）。年月までしか無い日付、年の無い日付は書かず、日を職員に聞く。日を補わない。別々の数字を組み合わせて日付を作らない（「11 月 2 級」の 2 を日にしない）。原文で行をまたいでいる年月日、「30 日分」「30 日ごろ」も書かない
    - 和暦（令和・平成・昭和。元年を含む）の年月日は、西暦に直した値を書く。書き込み受付が同じ換算をして確かめ、換算したことを注意で返す。合わなければ止まる。`R9.3.31` などの略記は書かず、職員に聞く
    - 例外は一つだけ：引用に年のある「○年○月末まで」「○年○月末日」（西暦か和暦）があるときは、値を `YYYY-MM` と書く。月の末日への換算は書き込み受付が行い、換算したことを注意で返す。自分で末日を書かない（止まる）。「ごろ」が付くもの、年の無いもの、月だけのものは書かない
16. **職員が後から答えた日付や指定は、職員の言葉のままの補足メモを原文にする。** 職員に「補足メモ（記録者、日付）」の形で書いてもらい、その文をそのまま原文に足して、そこから引用する。職員の答えを言い換えたり、メモを代わりに書いたり、印を足したりしない。職員の判断で決めた日は、メモにそう書いてもらう
17. **後見の関わりは、任意後見の効力前だけを案にする。** 引用に、任意後見の契約をしたことと、まだ効力が無いことがはっきり書かれているときだけ、`involvements` に `kind: Guardianship`・`guardianshipType: VoluntaryGuardianshipContracted` で書く。効力の有無が読めないとき、効力が生じていると読めるとき、法定後見（後見・保佐・補助）は、案にせず事実として残し、職員に知らせる。受任者は推し量らない：引用に機関の名前があれば `orgName` に写し、無ければ何も書かない（`orgId` は書かない）。契約の日が年月までなら書かない。親が親自身のために結んだ任意後見は、その親（`concerns`）の関わりにする。引用に続柄の語（母・姉など）があって誰の契約か分からないときは、決めずに職員に聞く。解除・取消しなどで契約が今は無いとき、原文のほかの所に効力が生じた・監督人が選任された・解除したと書かれているとき、根拠が見立て（推測）だけのときも、案にしない。「監督人がいない」だけでは効力前と読まない。通った案には、誰の契約か・解除されていないか・効力が生じていないかを原文で確かめるよう、職員に伝える。任意後見と関係の無い文（例「携帯電話の契約は解約した」）で止まったときは、職員に補足メモ（16）を書いてもらい、**メモを元の原文に足さず、メモだけを原文にして出し直す**（足すと、無関係な文が原文に残るので、また止まる）。メモには「本人は任意後見の契約をしている。まだ効力はない」のように書いてもらい、解除・解約・終了などの語は入れない（「解除されておらず」のような打ち消しも止まる）。メモを代わりに書かない
18. 開発と試験では架空の文だけを使う

## 案の形

```text
{"documentKind": "OwnCaseRecord"（自分の記録） | "ProvisionDocument"（他の機関からの書面）,
 "providerName": 書面のときだけ。原文に書かれた提供元の名前,
 "receivedOn": "YYYY-MM-DD"（書面を受けた日。任意）,
 "newPeople": [{"ref", "relation"?: {"kind", "quote"}}]（任意。役割の名前で呼ぶ人。実名は書かない。relation は本人との続柄）,
 "facts": [{"quote", "text"?, "recordKind", "certainty", "providerCertainty"?（書面のとき）,
            "informantKind", "aboutDate"?, "heardOn"?, "toldBy"?}],
 "involvements": [{"quote", "kind", "orgName"?（引用に書かれた機関の名前）, "serviceTypeName"?（原文のサービスの種類）, "howEnded"?（"Ongoing" だけ。orgName のあるときだけ）, "endDate"?（終了予定日。orgName のあるときだけ）, "guardianshipType"?（kind が Guardianship のときだけ。VoluntaryGuardianshipContracted だけ）, "orgId"?, "concerns"?}]（任意）,
 "ngActions": [{"quote", "action", "riskLevel", "reason"?}]（任意。禁忌の候補）,
 "carePreferences": [{"quote", "category", "instruction"}]（任意。推奨ケアの候補。優先度は書かない）,
 "supportLog": {"quote", "date", "contactKind"?, "situation", "action"?, "nextAction"?, "note"?}（任意。面接記録。面接 1 回に一つ）,
 "certificates": [{"quote", "type", "grade"?, "issuedDate"?, "nextRenewalDate"?}]（任意。手帳・受給者証）,
 "conditions": [{"quote", "name", "diagnosisDate"?}]（任意。診断）,
 "wishes": [{"quote", "content"}]（任意。本人の希望）,
 "careRoles": [{"quote", "name", "frequency"?, "note"?, "performedBy"?（担っている人。PER-… か newPeople の ref）}]（任意。親などが担っている役割）,
 "publicAssistances": [{"quote", "type", "startDate"?, "endDate"?}]（任意。年金・手当）,
 "lifeHistories": [{"quote", "episode", "era"?}]（任意。生活歴）}
```

- 手帳の `type`：`IntellectualDisabilityHandbook`（療育手帳）・`PhysicalDisabilityHandbook`（身体障害者手帳）・`MentalDisabilityHandbook`（精神障害者保健福祉手帳）・`DisabilityServiceRecipientCertificate`（障害福祉サービス受給者証）・`ChildDayServiceRecipientCertificate`（通所受給者証）・`SupportiveMedicalCareCertificate`（自立支援医療受給者証）・`Other`
- 年金・手当の `type`：`PublicAssistance`（生活保護）・`DisabilityBasicPension`（障害基礎年金）・`DisabilityEmployeesPension`（障害厚生年金）・`SpecialDisabilityAllowance`（特別障害者手当）・`SpecialChildRearingAllowance`（特別児童扶養手当）・`Other`
- 親の役割に優先度は書かない（判断を含む。職員が決める）

- `recordKind`：`Observation`（職員が見た）・`Interview`（聞いた）・`Notification`・`MeetingMinutes`・`Plan`・`Document`
- `informantKind`：`Self`（本人）・`Family`・`Agency`・`Neighbor`・`DocumentOnly`
- 書面では確度を二段で持つ：`providerCertainty` は原文の印、`certainty` は受けた側から見た確度（点検が決まった値を求める）
- `riskLevel`：`LifeThreatening`（生命に関わる）・`Panic`（パニック誘発）・`Discomfort`（不快）。推奨ケアと親の役割の優先度は書かない（職員が決める）
- `contactKind`：`Visit`（訪問）・`OfficeVisit`（来所）・`Phone`（電話）・`Accompaniment`（同行）・`Meeting`（会議）・`Correspondence`（文書・メール・FAX 等）。合わなければ書かない。`date` は接触の日（`YYYY-MM-DD`。原文に年まであるときだけ）
- 他の機関の書面（`ProvisionDocument`）は、`submit_proposal` に出しても、その場では書かれない。提供元の候補と候補の印が返る。下の「進め方」の 5 の「書面の提供元」のとおりに、職員が選んだ後に `choose_provider` を呼ぶ
- 書面の中の推測や意見は、確認済みにしない。`providerCertainty` は原文の印のまま（【推測】なら `Inference`、印が無ければ `Unspecified`）。受けた側の `certainty` は、どの印でも `Confirmed` にならない
- 書面の関わりに機関の名前（`orgName`）を書いた案は、今は止まる。関わりは書かず、事実として残す

## 禁忌・推奨ケアは二段で扱う（台帳 G-63。正典 v0.9 §6）

1. **根拠が同じ案の中にあるとき**：その話をまず事実（`facts`）として引用で残し、`ngActions`・`carePreferences` の候補の `quote` に、その事実の引用をそのまま書く。ゲートが根拠（`EVIDENCED_BY`）で結び、`Pending` で入れる。承認は一つずつ
   - 候補に確度を書かない（根拠の事実の確度を引き継ぐ）
   - `action`・`instruction` などに、引用に無い数字を足さない
   - 根拠が見立て（`Inference`）だけなら、禁忌の候補にしない（守ること 10）
2. **根拠が同じ案の中に無いとき**（前に聞いた話・職員の記憶など）：候補にしない。分かっている範囲を事実として残し、「禁忌の候補」として引用を並べて職員に知らせる（禁忌には根拠の記録が要る。SEMANTICS SEM-REC-03）

## 手順

1. 原文を受け取る（貼り付け・添付）。対象の本人の仮名（`C-……`）を職員に聞く（名前から探さない。clientId は書かない）
2. 上の「守ること」に沿って案（JSON）を作る
   - **新しい人を案に入れる前に**、nest-personal の `read_personal_cypher` で、この本人に既にいる人の続柄（`RELATED_TO`）を読む（例：`MATCH (p:Person)-[r:RELATED_TO]->(:Client {displayCode: $code}) RETURN p.personId AS person, r.kind AS kind, r.status AS status`）。同じ続柄の人がいれば「既にいる〈続柄〉の人（PER-…）として結びますか」と職員に尋ね、自分では決めない（同じ続柄でも別人のことがある。姉と兄はどちらも `Sibling`）。「同じ人」と言われたら `toldBy: "PER-…"` で指し、新しい人を作らない
3. 案の要点（事実の件数・面接記録・禁忌と推奨ケアの候補）と、候補にできなかった「禁忌の候補」（引用の一覧。二段の 2）を職員に示す
4. **仮名を復唱する**：「対象は C-…… の本人です。この本人に未確定で入れてよいですか」と仮名を一字ずつそのまま書いて聞き、職員の「はい」を待つ。違うと言われたら仮名を聞き直す。「はい」が無ければ出さない
5. 「はい」の後に、書き込み受付（MCP `nest-gate`）の submit_proposal を呼ぶ：`code` に仮名、`original` に職員が渡した原文をそのまま、`proposal` に案
6. 返事の `summary`（入れた先の仮名と件数。止まったときは「…には何も入れていない（0 件）」）を、通っても止まっても最初にそのまま伝え、仮名と件数を職員に見てもらう（復唱した仮名と同じか）
   - **通ったら**（`ok` が真）：「未確定で入った。承認は職員が一件ずつ、引用を見てから行う」を伝える。注意（`warnings`）があれば、そのまま伝える
   - **書面の提供元（返事に `providerChoice` があるとき）**：書面はまだ何も書かれていない。次の順にする
     1. 原文の提供元の名前（`providerName`）と、候補の**全部**を番号つきで職員に見せる（名前・所在地・見分ける情報。返事の順のまま。見分ける情報 `detail` は、種類・サービスの種類・事業所番号）
     2. `selectable` が偽の候補（名前も所在地も見分ける情報も同じ機関がほかにある）は、番号つきで見せたうえで「見分けられないので選べない」と添える。どちらかに決めない。候補の印が無い（`choiceToken` が空）ときは、選べる候補が無いので、職員に伝えて止まる
     3. 「どれですか」と尋ねる。**自分で選ばない。おすすめや「たぶんこれ」を付けない。候補が一件でも尋ねる**
     4. 職員が会話で番号を答えた後にだけ、`choose_provider` を呼ぶ。`provider_name_in_document` に原文の提供元の名前、`chosen_org_name`・`chosen_org_location`・`chosen_org_detail`・`chosen_org_id` に選ばれた候補の `name`・`location`・`detail`・`orgId` をそのまま、`choice_token` に候補の印。Claude Desktop が可否を聞くので、職員に「原文の提供元の名前と、選んだ機関の名前・所在地・見分ける情報を読んでから許可してください」と伝える
     5. 「無い」「分からない」と言われたら呼ばない。書面は入れない（機関を選ばずに入れる道は無い）
     6. 候補が無いとき（`providerChoice` が無く、理由に「候補が無い」）：書かずに止まる。似た名前で出し直さない。職員に伝え、管理者に資源の側を確かめてもらう
     7. 止まったら印は使い切り。`submit_proposal` からやり直し、候補を見せ直す。印の有効は数分
   - **機関の候補（`orgChoices`）があれば**：関わりごとに、候補を番号つきで見せる（名前・所在地・見分ける情報 `detail`＝種類・サービスの種類・事業所番号。所在地は、機関の住所。無ければ「拠点の住所 …」（サービスの拠点の住所。複数なら全部）。どちらも無ければ区域の名前と「住所の登録なし」。受け取った `location` と `detail` は、一字も変えずに見せ、そのまま渡す。返事の順のまま。並べ替えない・減らさない・おすすめを付けない。`truncated` なら「上限で切れている」と添える。`selectable` が偽の候補は「見分けられないので選べない」と添える）。「『つばさ』の機関はどれですか。番号で答えてください。無ければ『無い』と答えてください」と尋ねる。**自分で選ばない**（候補が一件でも尋ねる。案のサービスの種類と合いそうでも決めない）。職員が会話で番号を答えた後にだけ、`link_organization`（`nest-gate`）を呼ぶ（`code` は仮名、`involvement_id` と `org_name_in_document` は `orgChoices` の `involvementId` と `orgName`、`chosen_org_name`・`chosen_org_location`・`chosen_org_detail`・`chosen_org_id` は選ばれた候補の `name`・`location`・`detail`・`orgId` をそのまま、`choice_token` は `orgChoices` の `choiceToken`）。Claude Desktop が可否を聞くので、職員に「原文の名前と、選んだ機関の名前・所在地・見分ける情報を読んでから許可してください」と伝える。候補の印は一度だけ、数分だけ有効。切れたとき・止まったときは `organization_candidates`（読むだけ）で候補を引き直し、見せ直す。返事の `summary` をそのまま伝える。「無い」と言われたら結ばない（関わりは機関未確定のまま）。候補が 0 件のときも尋ねずに「候補が無い。機関未確定のまま」と伝える
7. **止まったら**（`ok` が偽）：何も書かれていない。`errors` の理由をそのまま職員に示す（理由を読み替えない・言い換えて隠さない）。理由のとおりに案を作り直し、どこを直したかを示してから、手順 4 の復唱を経て出し直す
   - 「原文に無い」「引用に無い数字」と言われたら、その項目を消すか原文どおりに直す。原文に無いことを足して通さない
   - `stage` が `input`（仮名の本人がいない・本人が違う）なら作り直さず、仮名を職員に確かめる
   - `stage` が `gate` で、案では直せない理由（職員が Active でない など）なら、作り直さず管理者に伝えるよう職員に言う
   - 同じ理由で二度止まったら、三度目は出さずに職員に相談する
8. `nest-gate` が使えないとき（道具が無い・設定が無いと言われる）は、案（JSON）を職員に渡して止まる。管理者の予備の道具（`scripts/submit_proposal.py`）で通してもらう

## 例（架空）

<!-- example-original -->
```text
架空の面接記録（例）
2026-11-02 訪問
自宅を訪問。母と本人に会う。
- 10月2日、母が電話で話した。後ろから急に声をかけるとパニックになる【伝聞】
- 本人は、音楽を聴くと落ち着くと話した【本人の話】
- 受給者証の更新のことで、区役所の窓口に行ったことがある【伝聞】
- 予定が急に変わると落ち着かないのだろうと、私は受け取った【推測】
- 次回は通院に同行することを母と確認。
```

<!-- example-proposal -->
```json
{"documentKind": "OwnCaseRecord",
 "newPeople": [{"ref": "mother",
                "relation": {"kind": "Parent", "quote": "10月2日、母が電話で話した。後ろから急に声をかけるとパニックになる"}}],
 "facts": [
  {"quote": "自宅を訪問。母と本人に会う。",
   "recordKind": "Observation", "certainty": "Unspecified", "informantKind": "Agency"},
  {"quote": "10月2日、母が電話で話した。後ろから急に声をかけるとパニックになる",
   "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "mother"},
  {"quote": "本人は、音楽を聴くと落ち着くと話した",
   "recordKind": "Interview", "certainty": "SelfReport", "informantKind": "Self", "toldBy": "client"},
  {"quote": "受給者証の更新のことで、区役所の窓口に行ったことがある",
   "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "mother"},
  {"quote": "予定が急に変わると落ち着かないのだろうと、私は受け取った",
   "recordKind": "Observation", "certainty": "Inference", "informantKind": "Agency"}],
 "involvements": [
  {"quote": "受給者証の更新のことで、区役所の窓口に行ったことがある", "kind": "Administrative"}],
 "ngActions": [
  {"quote": "10月2日、母が電話で話した。後ろから急に声をかけるとパニックになる",
   "action": "後ろから急に声をかける", "riskLevel": "Panic"}],
 "supportLog": {"quote": "自宅を訪問。母と本人に会う。", "date": "2026-11-02", "contactKind": "Visit",
                "situation": "自宅。母と本人", "action": "母と本人に会い、話を聞いた",
                "nextAction": "次回は通院に同行する（母と確認）"}}
```

- 本人は仮名で指すので、案に `clientId` を書かない。出す前に「対象は C-…… の本人です。この本人に未確定で入れてよいですか」と復唱する
- 面接 1 回を `supportLog` 一つにし、根拠は接触の一文（「自宅を訪問。母と本人に会う。」）の事実に結ぶ。次の調整は `nextAction` に置き、事実にしない。`effectiveness` は書かない
- 見立て（「予定が急に変わると落ち着かないのだろうと、私は受け取った」）は `Inference`。職員が自分で見たことから受け取ったので `informantKind` は `Agency`、記録の種類は観察に合わせて `Observation`、`toldBy` は書かない。これだけを根拠に禁忌の候補は作らない
- 禁忌の候補は、母の話の事実を根拠に指す。確度は根拠の事実の `Hearsay` を引き継ぐので、候補には書かない
- 「音楽を聴くと落ち着く」は推奨ケアの候補にもできるが、どう支えるか（`instruction`）が原文に無いので、事実として残すだけにした
- 「10月2日」には年が無いので、`aboutDate` を書かない
- 母は名札 `mother` で指し、名前を書かない。原文に「母」とあるので、続柄 `Parent` を、その語が読める事実の引用と一緒に書く（確度は根拠の事実の `Hearsay` を写すので書かない）。出す前に照会口で既にいる人の続柄を読み、`Parent` の人がいれば職員に尋ねる
- 窓口の機関は推定の候補が渡されていないので `orgId` を書かない（機関未確定）
