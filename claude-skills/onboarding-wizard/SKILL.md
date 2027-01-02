---
name: onboarding-wizard
description: 新しい本人の初回面接で、7 本の柱に沿って聞き取りを案内し、聞き漏らしを防ぐスキル。登録済みの項目と未確認の項目を個人の側の DB から読み（仮名 displayCode）、聞いた話は narrative-extractor の書き込みの案にする。「新規登録」「新しい利用者」「インテーク」「初回面接」「初回アセスメント」などの発言時に使う。DB には書かない。
---

# onboarding-wizard：初回面接の案内

**呼ぶ言い方：**「C-…… の初回面接をします。聞くことを案内してください」

## なぜ要るか

初回面接は「聞いたが無かった」と「まだ聞いていない」が最も入り混じる場面。聞き漏らしを防ぎ、聞いた話を根拠つきで残す（計画 N-27f）。

## 決まり

- **このスキルは DB に書かない。** 書くのはゲートだけ
- **本人の作成（氏名・生年月日）は Claude の外で行う。** 名前を受け取る道具は無い（SEMANTICS SEM-REC-02。台帳 G-42 (2)）。職員が手元の入口で本人を作り、仮名（`displayCode`）を受け取ってから、このスキルを使う。同じ人の重なりの確かめもその入口で行う
- 聞いた話は `narrative-extractor` の書き込みの案（JSON）にする。禁忌・推奨ケアは、同じ案の事実の引用を根拠にした候補にする（台帳 G-63）
- 語りの中の人は役割の名前で書く（母・主治医・担当の相談員。SEMANTICS SEM-REC-01）
- 道具は MCP `nest-personal` の `read_personal_cypher`（登録の状況を見るだけ）

## 「無い」と言われたら

「特にないです」は、確認（`Review`）として残す必要がある。残さなければ、以後「確かめたうえで無い」と「まだ聞いていない」が区別できない。

- 誰に聞いたか（本人・家族・機関）を必ず控える
- **確認の記録は職員がゲートの操作で作る**（`nest.gate.write.record_review`。計画 N-20a）。人が確かめた記録なので、入口の案（`narrative-extractor`）には入れず、Claude は作らない。職員の ID・確かめた日時・領域（`reviewDomain`）が要り、確かめた話の記録（`Record`）に `CONFIRMS` で結ぶ。だから先に、「無い」と言われた聞き取りそのものを事実の案（例「母に聞くと、してはいけないことは特に無いと言った【伝聞】」）にしてゲートに通す
- チェックリストに「確認の記録を作るもの」として、何を・誰に聞いて「無い」と言われたかを書き、職員に渡す
- 聞けていない項目に確認を作らない（未確認のまま残すのが正しい）

## 聞き取りの順（7 本の柱）

**最初に必ず**
1. 本人性：生活の歴史のキーになる出来事、本人・家族の願い（`LifeHistory`・`Wish`）
2. ケアの暗黙知：**禁忌**（してはいけないこと。生命に関わる／パニックを招く／不快・ストレス）、推奨ケア（食事・入浴・睡眠・移動・やりとり）、特性・診断。「〇〇するとどうなりますか」「してはいけないことはありますか」と具体的に聞く
3. 危機管理の網：キーパーソン（順位）、主治医、医療の機関。連絡先の電話番号は Claude の外の入口で登録する

**初回か 2 回目**
4. 法的基盤：手帳・受給者証（種類・等級・次の更新日）、後見・保佐・補助・任意後見・任意代理
5. 親の機能移行：親が担っている役割 → `resilience-checker`

**支援の始まりの後に順に**
6. 金銭の安全：年金・手当・生活保護、金銭の管理
7. 多機関の連携：関わっている機関

## 登録の状況を見る照会

### 1. 項目ごとの件数（確定と未確定を分ける）と確認

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (c)-[:HAS_HISTORY]->(h:LifeHistory) WHERE h.status IN ['Active', 'Pending']
WITH c, today, sum(CASE WHEN h.status = 'Active' THEN 1 ELSE 0 END) AS hA, sum(CASE WHEN h.status = 'Pending' THEN 1 ELSE 0 END) AS hP
WITH c, today, {active: hA, pending: hP} AS history
OPTIONAL MATCH (c)-[:HAS_WISH]->(w:Wish) WHERE w.status IN ['Active', 'Pending']
WITH c, today, history, sum(CASE WHEN w.status = 'Active' THEN 1 ELSE 0 END) AS wA, sum(CASE WHEN w.status = 'Pending' THEN 1 ELSE 0 END) AS wP
WITH c, today, history, {active: wA, pending: wP} AS wishes
UNWIND ['LifeThreatening', 'Panic', 'Discomfort'] AS level
OPTIONAL MATCH (c)-[:MUST_AVOID]->(n:NgAction {riskLevel: level}) WHERE n.status IN ['Active', 'Pending']
WITH c, today, history, wishes, level,
     sum(CASE WHEN n.status = 'Active' AND NOT (n.validTo IS NOT NULL AND n.validTo < today) THEN 1 ELSE 0 END) AS nA,
     sum(CASE WHEN n.status = 'Pending' THEN 1 ELSE 0 END) AS nP,
     sum(CASE WHEN n.status = 'Active' AND n.validTo IS NOT NULL AND n.validTo < today THEN 1 ELSE 0 END) AS nE
WITH c, today, history, wishes, collect({riskLevel: level, active: nA, pending: nP, expired: nE}) AS ngActions
OPTIONAL MATCH (c)-[:REQUIRES]->(p:CarePreference) WHERE p.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions,
     sum(CASE WHEN p.status = 'Active' AND NOT (p.validTo IS NOT NULL AND p.validTo < today) THEN 1 ELSE 0 END) AS pA,
     sum(CASE WHEN p.status = 'Pending' THEN 1 ELSE 0 END) AS pP,
     sum(CASE WHEN p.status = 'Active' AND p.validTo IS NOT NULL AND p.validTo < today THEN 1 ELSE 0 END) AS pE
WITH c, today, history, wishes, ngActions, {active: pA, pending: pP, expired: pE} AS carePreferences
OPTIONAL MATCH (c)-[:HAS_CONDITION]->(cd:Condition) WHERE cd.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions, carePreferences, sum(CASE WHEN cd.status = 'Active' THEN 1 ELSE 0 END) AS cdA, sum(CASE WHEN cd.status = 'Pending' THEN 1 ELSE 0 END) AS cdP
WITH c, today, history, wishes, ngActions, carePreferences, {active: cdA, pending: cdP} AS conditions
OPTIONAL MATCH (:Person)-[rt:RELATED_TO {kind: 'KeyPerson'}]->(c) WHERE rt.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions, carePreferences, conditions,
     sum(CASE WHEN rt.status = 'Active' AND (rt.until IS NULL OR rt.until >= today) THEN 1 ELSE 0 END) AS rtA,
     sum(CASE WHEN rt.status = 'Pending' AND (rt.until IS NULL OR rt.until >= today) THEN 1 ELSE 0 END) AS rtP,
     sum(CASE WHEN rt.until < today THEN 1 ELSE 0 END) AS rtE
WITH c, today, history, wishes, ngActions, carePreferences, conditions, {active: rtA, pending: rtP, ended: rtE} AS keyPersons
OPTIONAL MATCH (:Person)-[rt:RELATED_TO {kind: 'PrimaryDoctor'}]->(c) WHERE rt.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons,
     sum(CASE WHEN rt.status = 'Active' AND (rt.until IS NULL OR rt.until >= today) THEN 1 ELSE 0 END) AS rtA,
     sum(CASE WHEN rt.status = 'Pending' AND (rt.until IS NULL OR rt.until >= today) THEN 1 ELSE 0 END) AS rtP,
     sum(CASE WHEN rt.until < today THEN 1 ELSE 0 END) AS rtE
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, {active: rtA, pending: rtP, ended: rtE} AS primaryDoctors
OPTIONAL MATCH (c)-[:HAS_CERTIFICATE]->(ct:Certificate) WHERE ct.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, ct.type AS ctType, sum(CASE WHEN ct.status = 'Active' THEN 1 ELSE 0 END) AS ctA, sum(CASE WHEN ct.status = 'Pending' THEN 1 ELSE 0 END) AS ctP
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors,
     collect(CASE WHEN ctType IS NULL THEN NULL ELSE {type: ctType, active: ctA, pending: ctP} END) AS certificates
OPTIONAL MATCH (r:CareRole)-[:ROLE_FOR]->(c) WHERE r.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, sum(CASE WHEN r.status = 'Active' THEN 1 ELSE 0 END) AS rA, sum(CASE WHEN r.status = 'Pending' THEN 1 ELSE 0 END) AS rP
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, {active: rA, pending: rP} AS careRoles
OPTIONAL MATCH (c)-[:RECEIVES]->(pa:PublicAssistance) WHERE pa.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, careRoles, pa.type AS paType,
     sum(CASE WHEN pa.status = 'Active' AND (pa.endDate IS NULL OR pa.endDate >= today) THEN 1 ELSE 0 END) AS paA,
     sum(CASE WHEN pa.status = 'Pending' AND (pa.endDate IS NULL OR pa.endDate >= today) THEN 1 ELSE 0 END) AS paP,
     sum(CASE WHEN pa.endDate < today THEN 1 ELSE 0 END) AS paE
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, careRoles,
     collect(CASE WHEN paType IS NULL THEN NULL ELSE {type: paType, active: paA, pending: paP, ended: paE} END) AS assistance
OPTIONAL MATCH (i:Involvement)-[:CONCERNS]->(c) WHERE i.status IN ['Active', 'Pending']
WITH c, today, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, careRoles, assistance, i,
     CASE WHEN i IS NULL THEN NULL
          WHEN i.howEnded IN ['Lapsed', 'DeclinedByPerson', 'EndedByAgency', 'Transitioned']
               OR (i.endDate IS NOT NULL AND i.endDate < today) THEN 'Ended'
          WHEN i.startDate IS NOT NULL AND i.startDate > today THEN 'NotStarted'
          WHEN i.howEnded = 'Unknown' THEN 'UnknownEnd'
          WHEN i.endDate IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS istate
WITH c, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, careRoles, assistance, i.kind AS iKind, i.guardianshipType AS gType,
     sum(CASE WHEN istate <> 'Ended' AND i.status = 'Active' THEN 1 ELSE 0 END) AS iA,
     sum(CASE WHEN istate <> 'Ended' AND i.status = 'Pending' THEN 1 ELSE 0 END) AS iP,
     sum(CASE WHEN istate = 'UnknownEnd' THEN 1 ELSE 0 END) AS iU,
     sum(CASE WHEN istate = 'Ended' THEN 1 ELSE 0 END) AS iE
WITH c, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, careRoles, assistance,
     collect(CASE WHEN iKind IS NULL THEN NULL ELSE {kind: iKind, guardianshipType: gType, active: iA, pending: iP,
             unknownEnd: iU, ended: iE} END) AS involvements
RETURN c.displayCode AS code, history, wishes, ngActions, carePreferences, conditions, keyPersons, primaryDoctors, certificates, careRoles, assistance, involvements
```

確認の状況と、取り消した数は、別の照会で読む：

```cypher
MATCH (c:Client {displayCode: $code})
UNWIND ['NgAction', 'CarePreference', 'KeyPerson', 'Guardianship', 'Certificate', 'CareRole'] AS domain
OPTIONAL MATCH (v:Review {domain: domain})-[:ABOUT]->(c) WHERE v.status = 'Active'
WITH c, domain, max(v.reviewedAt) AS lastReviewedAt, collect(DISTINCT v.informantKind) AS informantKinds
OPTIONAL MATCH (c)--(t)<-[:AUDIT_FOR]-(a:AuditLog)
  WHERE a.action = 'Inactivate' AND t.status = 'Inactive' AND (a.targetLabel = domain OR (domain = 'Guardianship' AND a.targetLabel = 'Involvement' AND t.kind = 'Guardianship'))
WITH c, domain, lastReviewedAt, informantKinds, count(DISTINCT t) AS items, max(a.at) AS itemsAt
OPTIONAL MATCH (p:Person)-[rt:RELATED_TO]->(c)
  WHERE domain = 'KeyPerson' AND rt.kind = 'KeyPerson' AND rt.status = 'Inactive'
OPTIONAL MATCH (b:AuditLog)-[:AUDIT_FOR]->(p) WHERE b.action = 'Inactivate' AND b.targetLabel = 'RELATED_TO'
WITH c, domain, lastReviewedAt, informantKinds, items, itemsAt,
     count(DISTINCT CASE WHEN b IS NULL THEN NULL ELSE p END) AS people, max(b.at) AS peopleAt
WITH c, domain, lastReviewedAt, informantKinds, items + people AS withdrawn,
     CASE WHEN itemsAt IS NULL THEN peopleAt WHEN peopleAt IS NULL OR peopleAt < itemsAt THEN itemsAt ELSE peopleAt END AS lastWithdrawnAt
OPTIONAL MATCH (:Person)-[et:RELATED_TO]->(c)
  WHERE domain = 'KeyPerson' AND et.kind = 'KeyPerson' AND et.status = 'Active' AND et.until < date({timezone: 'Asia/Tokyo'})
WITH c, domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, count(et) AS kpEnded, max(et.until) AS kpEndedOn
OPTIONAL MATCH (eg:Involvement {kind: 'Guardianship'})-[:CONCERNS]->(c)
  WHERE domain = 'Guardianship' AND eg.status = 'Active'
    AND (NOT eg.howEnded IN ['Ongoing', 'Unknown'] OR eg.endDate < date({timezone: 'Asia/Tokyo'}))
WITH domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, kpEnded, kpEndedOn,
     count(eg) AS gdEnded, max(eg.endDate) AS gdEndedOn,
     sum(CASE WHEN eg IS NOT NULL AND eg.endDate IS NULL THEN 1 ELSE 0 END) AS endedUndated
WITH domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, endedUndated, kpEnded + gdEnded AS ended,
     CASE WHEN domain = 'KeyPerson' THEN kpEndedOn ELSE gdEndedOn END AS lastEndedOn
RETURN domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, ended, lastEndedOn, endedUndated,
       lastReviewedAt IS NOT NULL AND (lastWithdrawnAt IS NULL OR lastReviewedAt > lastWithdrawnAt)
       AND endedUndated = 0
       AND CASE WHEN lastReviewedAt IS NULL OR lastEndedOn IS NULL THEN true
                ELSE date({date: datetime({datetime: lastReviewedAt, timezone: 'Asia/Tokyo'})}) > lastEndedOn END AS confirmed
```

領域ごとに、最後の確認（`lastReviewedAt`）、誰に聞いたか（`informantKinds`）、取り消した数（`withdrawn`）、確認済みと言えるか（`confirmed`）を返す。

`confirmed` が真の領域だけ、0 件のときに「確認済み（0 件）」と言える。時刻を自分で比べず、`confirmed` で決める。取り消しの読み方（SEMANTICS SEM-WDR-01）：

- `withdrawn` は、その領域で取り消したもの（そもそも事実でなかったと職員が承認したもの。取り違え・別人の書面・読み違い）の数。**取り消したものの中身は、どの照会でも出さない**。数だけを出す
- 取り消しがあった領域（`withdrawn` が 1 以上）で有効なものが 0 件のときは、取り消しより後の確認（`reviewedAt` が `lastWithdrawnAt` より後）が無ければ「未確認（取り消した禁忌が n 件）」と出す。同じ時刻・前の確認は数えない
- `withdrawn` が 0 でも、`confirmed` が偽なら「未確認」（確認の記録が取り消されて、残っていないことがある）
- `ended` は、終わったキーパーソン（`until` が昨日以前）の数。**確認の後に終わった人がいて、今のキーパーソンが 0 人のときは、「確認済み（0 件）」と言わず「未確認（終わった人が n 人）」と出す**（`confirmed` が偽になる。最後の終わりの日 `lastEndedOn` より後の日の確認だけを数える。同じ日の確認は数えない。正典 v0.18。SEMANTICS SEM-HND-01）。ほかの領域では `ended` は 0
- 後見も同じ形で読む（2027-01-02 河原さん。台帳 G-177）。領域 `Guardianship` の `ended` は、終わった後見（状態は有効で、終わり方が終了か、終わりの日 `endDate` が昨日以前）の数。**確認の後に終わった後見があって、今の後見が 0 件のときは、「確認済み（0 件）」と言わず「未確認（終わった後見が n 件）」と出す**（最後の終わりの日より後の日の確認だけを数える）。`endedUndated` は、そのうち終わりの日が書かれていないものの数。1 以上なら、いつ終わったかを確認の日と比べられないので、確認があっても `confirmed` は偽になる。「未確認（終わった後見が n 件。終わりの日の記入なし）」と出す
- この照会は、禁忌の理由（`reason`）を読む照会と分けて流す（照会口は、操作の記録と `reason` が同じ文にあると止める）
- **取り消したものは「登録済み」「聞いた」に数えない**（上の照会の `active`・`pending` には入らない）。取り消しがあった領域は、もう一度聞き取る項目としてチェックリストに書く

**0 行は「仮名が見つからない」。** チェックリストを作らず、そう伝える。「今日」は日本の日付（`Asia/Tokyo`）。

- どの項目も、確定（`active`）と未確定（`pending`。職員の承認を待っている）を分けて返す。**未確定だけの項目は「聞いた（未確定 … 件。承認がまだ）」と書き、確定と同じに扱わない**
- `ngActions` は危険度ごと（生命に関わる・パニックを招く・不快・ストレス）に、0 件の危険度も返す。**危険度ごとに聞いたかどうかを書く。**「不快・ストレス」が 1 件あっても、「生命に関わる」が 0 件なら、そこは聞けていないかもしれない
- **失効**：`ngActions`・`carePreferences` の `expired` は、失効した禁忌・推奨ケアの数（終わりの日 `validTo` の翌日から失効。当日までは有効。SEMANTICS SEM-EXP-01）。`active` には入らない。**失効したものは「登録済み」「聞いた」に数えない。** 前は事実だったが今は当てはまらないものなので、その危険度・その項目は**今の様子を聞く**（「前は …… を避けていたが、今はどうか」）。有効 0 件で失効だけのときは、確認があっても「確認済み（0 件）」とだけ書かず、「有効 0 件・失効 … 件。今の様子を聞く」と書く
- `certificates` は種類ごと（療育手帳・身体障害者手帳・精神障害者保健福祉手帳・受給者証など）。返らなかった種類は登録が無い
- `involvements` は種類（`kind`）ごと。後見は類型（`guardianshipType`）ごとに分かれる。医療の関わり（`Medical`）と主治医（`primaryDoctors`）は柱 3 に書く。`ended` は終わった関わり（終わり方が終了、または終了日が昨日以前）で、「聞いた」に数えない。`unknownEnd` は終わったかどうか未確認の数（`active`・`pending` に含まれる）
- `assistance` は種類ごと（年金・手当・生活保護など）。`ended` は終了日が昨日以前のもの
- `keyPersons`・`primaryDoctors` の `ended` は、終わった続柄（`until` が昨日以前）。「聞いた」に数えない
- 確認の記録（二つ目の照会）は、領域・最後に確かめた日・誰に聞いたか（本人・家族・機関）。「0 件で確認あり」と書けるのは、`confirmed` が真の領域だけ。偽で取り消しがあれば「未確認（取り消した禁忌が n 件）」

**0 件のときの書き分け：**

| 項目 | 確認の領域 | 0 件で確認あり | 0 件で確認なし |
|---|---|---|---|
| 禁忌（`ngActions`。危険度の合計が 0） | `NgAction` | 確認済み（0 件）— 確認の日・誰に聞いたか | 🚨 未確認 |
| 推奨ケア（`carePreferences`） | `CarePreference` | 同上 | 未確認 |
| キーパーソン（`keyPersons`） | `KeyPerson` | 同上 | 🚨 未確認 |
| 後見・任意代理（`involvements` の `Guardianship`・`AgencyContract`） | `Guardianship` | 同上 | 🚨 未確認 |
| 手帳・受給者証（`certificates`） | `Certificate` | 同上 | 未確認 |
| 親の担っている役割（`careRoles`） | `CareRole` | 同上 | 🚨 未確認 |
| 生活の歴史・願い・特性・主治医・公的扶助・後見のほかの関わり | 領域が無い | — | **未確認（この項目は確認の記録を残せない）** |

確認の領域は 6 つだけ（正典 `reviewDomain`）。領域が無い項目は、「無い」と聞いても確認の記録を残せないので、0 件のあいだは「未確認（この項目は確認の記録を残せない）」と書く。聞いた話そのもの（「母に聞くと、年金は受けていないと言った」）を事実の案にして残すよう、職員に伝える。

### 2. 未確定の記録・支援記録の数

```cypher
MATCH (n)-[:ABOUT]->(c:Client {displayCode: $code})
WHERE n.status = 'Pending' AND (n:Record OR n:SupportLog)
RETURN labels(n)[0] AS label, count(*) AS pending
```

項目ごとの未確定の数は照会 1 が返す。ここは、承認を待っている記録・支援記録の数だけ。

## チェックリストの形

```text
## 初回面接チェックリスト：C-……
### 🚨 未確認（件数 0 で確認も無い。最優先で聞く）
- 禁忌（危険度ごと）／キーパーソン／後見／親の担っている役割 ……
### ✅ 聞いた（項目ごと・種類ごとの件数。未確定は「未確定 …件（承認がまだ）」と分けて書く）
- 禁忌：生命に関わる …件／パニックを招く …件／不快・ストレス …件
- 手帳・受給者証：種類ごと　後見：類型ごと　公的扶助：種類ごと　主治医・医療の関わり
### 確認済み（0 件）— 確認の日・誰に聞いたか
### 未確認（この項目は確認の記録を残せない）
### 終わったもの（終わった関わり・終了した公的扶助・終わった続柄の件数。「聞いた」に数えない）
### 失効したもの（失効した禁忌・推奨ケアの件数。「聞いた」に数えない。今の様子を聞く）
### 次の面接で聞くこと（柱 4〜7）
### 確認の記録を職員が作るもの（「無い」と聞いたもの。誰に聞いたか）
```

0 件の項目を「なし」と書かない。確認があるものだけ「確認済み（0 件）」と書く。

## 関連スキル

`narrative-extractor`（聞いた話を案にする）、`resilience-checker`（親の役割）、`neo4j-support-db`、`visit-prep`
