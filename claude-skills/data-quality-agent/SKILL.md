---
name: data-quality-agent
description: 個人の側の DB（nest-support）の品質を点検し、更新期限・安全の情報の未確認・たまった未確定・根拠の無い事実・食い違い・機関未確定・列挙値の外れを見つけて報告するスキル。「データ品質」「データチェック」「整合性チェック」「更新漏れ」「期限チェック」「DB 監査」「データの健全性」などの話題、月次・週次の点検、支援会議の前の確認で使う。読むだけで、直すのはゲートを通した職員の操作。
---

# data-quality-agent：データの点検

**呼ぶ言い方：**「データの点検をしてください」

## 意義と決まり

記録の欠けや食い違いは、支援者が入れ替わったときに事故になる。定期的に点検し、**直すべきものを職員に並べて返す**（計画 N-27d）。

- **読むだけ。** 直す（足す・無効にする・承認する）のはゲートを通した職員の操作。このスキルから書かない
- 道具は MCP `nest-personal` の `read_personal_cypher`。本人は仮名（`displayCode`）で示す
- 包みは実名・電話・住所・生年月日・記録の原文を返さない。点検にそれらは使わない
- 「古い」の日数（`$days`）は職員に聞く。こちらで決めない
- 深刻度：**要対応**（安全・期限に直結）／**注意**／**参考**

## 点検の一覧

| # | 点検 | 深刻度 |
|---|---|---|
| 1 | 手帳・受給者証の更新期限（過ぎた・近い＝要対応、未記入＝注意）、等級の書かれていない手帳（注意） | 要対応／注意 |
| 2 | 安全の情報の未確認（禁忌・キーパーソン・後見が 0 件で、その領域の確認が無い） | 要対応 |
| 3 | たまった未確定（`Pending`）と、いちばん古いものの登録日 | 注意 |
| 4 | 根拠の記録の無い事実（`EVIDENCED_BY` が無い） | 注意 |
| 5 | 解決していない食い違い（`CONTRADICTS`） | 注意 |
| 6 | 機関未確定の関わり・終わり方を確かめていない関わり | 参考 |
| 7 | キーパーソンの順位の重なり・欠け | 注意 |
| 8 | 列挙値の外れ（ゲートを通らずに入ったもの） | 参考 |
| 9 | 失効：未確定の失効の案（承認がまだ）、終わりの日が近い禁忌・推奨ケア、失効したもの | 注意 |
| 10 | 取り消しの後：同じ書面から入った記録が残っている本人、最近取り消した禁忌（危険度ごとの件数。中身は出さない）、終わりの日があるのに有効な失効の案が無い禁忌・推奨ケア | 注意 |
| 11 | 本人に結ばれていない記録（`ABOUT` の無い記録）と、それだけを根拠にする事実の件数 | 注意 |
| 12 | 有効な人の、未確定の続柄（既にいる人に後から足した続柄で、承認がまだのもの）の本人ごとの件数 | 注意 |

意味の近い禁忌どうしで危険の度合いがばらついていないかの点検（前の版の「重みの横断の一貫性」）は、埋め込みをやめたので行わない（ADR-001 D10）。

## 照会

照会の「今日」は、どれも日本の日付（`Asia/Tokyo`）で決める。DB の時刻は UTC なので、引数の無い `date()` は使わない。

### 1. 更新期限

```cypher
MATCH (c:Client)-[:HAS_CERTIFICATE]->(ct:Certificate)
WITH c, ct, date({timezone: 'Asia/Tokyo'}) AS today
WHERE ct.status = 'Active'
  AND (ct.nextRenewalDate IS NULL OR ct.nextRenewalDate <= today + duration({days: $days}))
RETURN c.displayCode AS code, ct.type AS type, ct.nextRenewalDate AS nextRenewalDate,
       CASE WHEN ct.nextRenewalDate IS NULL THEN 'NotRecorded'
            WHEN ct.nextRenewalDate < today THEN 'Overdue' ELSE 'Soon' END AS state
ORDER BY nextRenewalDate, code
```

`state` の区分と未記入（`NotRecorded`）の書き方は `neo4j-support-db` の照会 8 と同じ。「期限が未記入（要確認）」と書き、書き漏れと決めつけない。

```cypher
MATCH (c:Client)-[:HAS_CERTIFICATE]->(ct:Certificate)
WHERE ct.status = 'Active' AND ct.grade IS NULL AND ct.type IN ['IntellectualDisabilityHandbook', 'PhysicalDisabilityHandbook', 'MentalDisabilityHandbook']
RETURN c.displayCode AS code, ct.type AS type, ct.certificateId AS id
```

### 2. 安全の情報の未確認

```cypher
MATCH (c:Client) WHERE c.status = 'Active'
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (c)-[:MUST_AVOID]->(n:NgAction) WHERE n.status IN ['Active', 'Pending']
WITH c, today, sum(CASE WHEN n IS NULL OR (n.validTo IS NOT NULL AND n.validTo < today) THEN 0 ELSE 1 END) AS ng,
     sum(CASE WHEN n.validTo IS NOT NULL AND n.validTo < today THEN 1 ELSE 0 END) AS ngExpired
OPTIONAL MATCH (p:Person)-[rt:RELATED_TO {kind: 'KeyPerson'}]->(c)
  WHERE rt.status IN ['Active', 'Pending'] AND (rt.until IS NULL OR rt.until >= today)
WITH c, ng, ngExpired, today, sum(CASE WHEN p IS NULL OR rt.since > today THEN 0 ELSE 1 END) AS keyPersons,
     sum(CASE WHEN rt.since > today THEN 1 ELSE 0 END) AS kpLater
OPTIONAL MATCH (:Person)-[er:RELATED_TO {kind: 'KeyPerson'}]->(c) WHERE er.status = 'Active' AND er.until < today
WITH c, ng, ngExpired, today, keyPersons, kpLater, count(er) AS kpEnded, max(er.until) AS kpEndedOn
OPTIONAL MATCH (i:Involvement {kind: 'Guardianship'})-[:CONCERNS]->(c)
  WHERE i.status IN ['Active', 'Pending'] AND i.howEnded IN ['Ongoing', 'Unknown'] AND (i.endDate IS NULL OR i.endDate >= today)
WITH c, ng, ngExpired, today, keyPersons, kpLater, kpEnded, kpEndedOn, count(i) AS guardianship
OPTIONAL MATCH (eg:Involvement {kind: 'Guardianship'})-[:CONCERNS]->(c)
  WHERE eg.status = 'Active' AND (NOT eg.howEnded IN ['Ongoing', 'Unknown'] OR eg.endDate < today)
WITH c, ng, ngExpired, keyPersons, kpLater, kpEnded, kpEndedOn, guardianship, count(eg) AS gdEnded, max(eg.endDate) AS gdEndedOn,
     sum(CASE WHEN eg IS NOT NULL AND eg.endDate IS NULL THEN 1 ELSE 0 END) AS gdUndated
OPTIONAL MATCH (c)--(wn)<-[:AUDIT_FOR]-(wa:AuditLog)
  WHERE wa.action = 'Inactivate' AND wa.targetLabel = 'NgAction' AND wn.status = 'Inactive'
WITH c, ng, ngExpired, keyPersons, kpLater, kpEnded, kpEndedOn, guardianship, gdEnded, gdEndedOn, gdUndated, count(DISTINCT wn) AS ngWithdrawn, max(wa.at) AS ngWithdrawnAt
OPTIONAL MATCH (wp:Person)-[wr:RELATED_TO {kind: 'KeyPerson'}]->(c) WHERE wr.status = 'Inactive'
OPTIONAL MATCH (wb:AuditLog)-[:AUDIT_FOR]->(wp) WHERE wb.action = 'Inactivate' AND wb.targetLabel = 'RELATED_TO'
WITH c, ng, ngExpired, keyPersons, kpLater, kpEnded, kpEndedOn, guardianship, gdEnded, gdEndedOn, gdUndated, ngWithdrawn, ngWithdrawnAt, max(wb.at) AS kpWithdrawnAt
OPTIONAL MATCH (wi:Involvement {kind: 'Guardianship'})-[:CONCERNS]->(c) WHERE wi.status = 'Inactive'
OPTIONAL MATCH (wc:AuditLog)-[:AUDIT_FOR]->(wi) WHERE wc.action = 'Inactivate'
WITH c, ng, ngExpired, keyPersons, kpLater, kpEnded, kpEndedOn, guardianship, gdEnded, gdEndedOn, gdUndated, ngWithdrawn, ngWithdrawnAt, kpWithdrawnAt, max(wc.at) AS gdWithdrawnAt
OPTIONAL MATCH (v:Review)-[:ABOUT]->(c) WHERE v.status = 'Active'
WITH c, ng, ngExpired, keyPersons, kpLater, kpEnded, kpEndedOn, guardianship, gdEnded, gdEndedOn, gdUndated, ngWithdrawn, ngWithdrawnAt, kpWithdrawnAt, gdWithdrawnAt,
     max(CASE WHEN v.domain = 'NgAction' THEN v.reviewedAt END) AS ngReviewedAt,
     max(CASE WHEN v.domain = 'KeyPerson' THEN v.reviewedAt END) AS kpReviewedAt,
     max(CASE WHEN v.domain = 'Guardianship' THEN v.reviewedAt END) AS gdReviewedAt
WITH c, ng, ngExpired, keyPersons, kpLater, kpEnded, kpEndedOn, guardianship, gdEnded, gdEndedOn, gdUndated, ngWithdrawn,
     ngReviewedAt IS NOT NULL AND (ngWithdrawnAt IS NULL OR ngReviewedAt > ngWithdrawnAt) AS ngConfirmed,
     kpReviewedAt IS NOT NULL AND (kpWithdrawnAt IS NULL OR kpReviewedAt > kpWithdrawnAt)
       AND CASE WHEN kpReviewedAt IS NULL OR kpEndedOn IS NULL THEN true
                ELSE date({date: datetime({datetime: kpReviewedAt, timezone: 'Asia/Tokyo'})}) > kpEndedOn END AS kpConfirmed,
     gdReviewedAt IS NOT NULL AND (gdWithdrawnAt IS NULL OR gdReviewedAt > gdWithdrawnAt)
       AND gdUndated = 0
       AND CASE WHEN gdReviewedAt IS NULL OR gdEndedOn IS NULL THEN true
                ELSE date({date: datetime({datetime: gdReviewedAt, timezone: 'Asia/Tokyo'})}) > gdEndedOn END AS gdConfirmed
WHERE (ng = 0 AND (ngExpired > 0 OR NOT ngConfirmed)) OR (keyPersons = 0 AND NOT kpConfirmed)
   OR (guardianship = 0 AND NOT gdConfirmed)
RETURN c.displayCode AS code, ng, ngExpired, ngWithdrawn, keyPersons, kpLater, kpEnded, guardianship, gdEnded, gdUndated, ngConfirmed, kpConfirmed, gdConfirmed
ORDER BY code
```

**取り消し**（SEMANTICS SEM-WDR-01）：`ngWithdrawn` は取り消した禁忌（そもそも事実でなかったと職員が承認したもの）の数。取り消したものの中身は出さない。`ngConfirmed`・`kpConfirmed`・`gdConfirmed` は、その領域で「確認済み」と言えるか。取り消しより後の確認（`reviewedAt` が最後の取り消しの時刻より後）だけを数え、同じ時刻や前の確認は数えない。取り消された確認の記録も数えない。有効 0 件で取り消しがあり、後の確認が無い本人は「未確認（取り消した禁忌が n 件）」と書く。

**今のキーパーソン**（2027-01-02 河原さん。台帳 G-179）：`keyPersons` は、今日のキーパーソンの数（始まりの日が先の人は数えない）。`kpLater` は、始まりの日が先の人（開始前）の数。今のキーパーソンが 0 人で、開始前の人がいる本人は、確認の記録が無ければ「未確認（開始前の人が n 人）」と書く。

**終わったキーパーソン**（正典 v0.18。SEMANTICS SEM-HND-01）：`kpEnded` は、終わったキーパーソン（`until` が昨日以前）の数。確認の後に終わった人がいて、今のキーパーソンが 0 人の本人は、確認の記録があっても返る（`kpConfirmed` が偽）。「未確認（終わった人が n 人）」と書く。最後の終わりの日より後の日の確認だけを数え、同じ日の確認は数えない。

**終わった後見**（2027-01-02 河原さん。台帳 G-177。SEMANTICS SEM-HND-01）：`gdEnded` は、終わった後見（状態は有効で、終わり方が終了か、終わりの日が昨日以前）の数。確認の後に終わった後見があって、今の後見が 0 件の本人は、確認の記録があっても返る（`gdConfirmed` が偽）。「未確認（終わった後見が n 件）」と書く。`gdUndated` は、そのうち終わりの日が書かれていないものの数。1 以上なら、いつ終わったかを確認の日と比べられないので、確認があっても返る。「未確認（終わった後見が n 件。終わりの日の記入なし）」と書く。

`ng` は有効な禁忌だけの数で、失効した禁忌（`ngExpired`）は数えない（終わりの日 `validTo` の翌日から失効。当日までは有効。SEMANTICS SEM-EXP-01）。**有効 0 件で失効した禁忌だけがある本人は、確認があっても必ず返る。** 確認（`Review`）が失効より前のものかもしれないので、`neo4j-support-db` の照会 9 で確認の日を見て、失効の後の確認が無ければ「未確認（有効 0 件・失効 … 件）」と書く。後の確認があれば「確認済み（0 件）」でよい。

報告では「禁忌は未確認」のように書く。「禁忌なし」と書かない。キーパーソンと後見は、今のものだけを数える（「今日」は日本の日付）。終了予定（今日か先の日付の `until`・`endDate`。その日までは続く）があるものは今のものに数え、終わった後見（終わり方が終了、または `endDate` が昨日以前）は数えない。終わった後見しか無い本人は「後見は未確認」に出る。

### 3. たまった未確定

```cypher
MATCH (n {status: 'Pending'})
WHERE n:NgAction OR n:CarePreference OR n:Condition OR n:Wish OR n:LifeHistory OR n:Involvement OR n:Record OR n:Person
   OR n:ChangeProposal
RETURN labels(n)[0] AS label, count(*) AS pending, min(n.registeredAt) AS oldest
ORDER BY pending DESC
```

### 4. 根拠の記録の無い事実

```cypher
MATCH (n)
WHERE (n:NgAction OR n:CarePreference OR n:Condition OR n:Wish OR n:LifeHistory OR n:CareRole OR n:Certificate
       OR n:PublicAssistance OR n:SupportLog OR n:Involvement OR n:Residence)
  AND n.status IN ['Active', 'Pending']
  AND NOT EXISTS { (n)-[:EVIDENCED_BY]->(er:Record) WHERE er.status IN ['Active', 'Pending'] }
RETURN labels(n)[0] AS label, count(*) AS withoutEvidence
ORDER BY withoutEvidence DESC
```

根拠に数えるのは、有効か未確定の記録だけ。取り消した・差し戻した記録だけを根拠にする事実は、「根拠の無い事実」に数える。

### 5. 解決していない食い違い

```cypher
MATCH (r:Record)-[k:CONTRADICTS]->(n)
WHERE k.resolvedAt IS NULL AND r.status IN ['Active', 'Pending']
OPTIONAL MATCH (r)-[:ABOUT]->(c:Client)
RETURN c.displayCode AS code, labels(n)[0] AS label, k.raisedAt AS raisedAt
ORDER BY raisedAt
```

取り消した・差し戻した記録からの食い違いは、数えない。

### 6. 機関未確定・終わり方を確かめていない関わり

```cypher
MATCH (i:Involvement)-[:CONCERNS]->(c:Client)
WHERE i.status IN ['Active', 'Pending']
OPTIONAL MATCH (x)-[:HAS_INVOLVEMENT]->(i)
WITH c, i, count(x) AS holders
WHERE holders = 0 OR i.howEnded = 'Unknown'
RETURN c.displayCode AS code, i.kind AS kind, holders = 0 AS orgUnknown, i.howEnded = 'Unknown' AS endUnknown
ORDER BY code
```

勤め先（`Employment`）は資源の側に載らないので、機関未確定でよい（正典 §4.5）。報告から外す。

### 7. キーパーソンの順位（欠け・重なり）

```cypher
MATCH (p:Person)-[rt:RELATED_TO {kind: 'KeyPerson'}]->(c:Client)
WHERE rt.status = 'Active' AND (rt.until IS NULL OR rt.until >= date({timezone: 'Asia/Tokyo'}))
OPTIONAL MATCH (:Person)-[ot:RELATED_TO {kind: 'KeyPerson'}]->(c)
  WHERE ot <> rt AND ot.rank = rt.rank AND ot.status = 'Active' AND (ot.until IS NULL OR ot.until >= date({timezone: 'Asia/Tokyo'}))
    AND (rt.until IS NULL OR ot.since IS NULL OR ot.since <= rt.until)
    AND (ot.until IS NULL OR rt.since IS NULL OR rt.since <= ot.until)
WITH c, rt.rank AS rank, rt, count(ot) AS clashes
WITH c, rank, sum(CASE WHEN rank IS NULL OR clashes > 0 THEN 1 ELSE 0 END) AS n
WHERE rank IS NULL OR n > 1
RETURN c.displayCode AS code, rank, n
ORDER BY code
```

`rank` が空の行は、順位の欠け（`n` はその本数）。ほかの行は、同じ順位で**期間が重なる**キーパーソン（`n` は重なっている本数）。期間は、始まりの日（`since`。空なら初めから）から終わりの日（`until`。空なら終わりなし。その日を含む）まで。交代で、前の人の終わりの日の翌日から次の人が始まるときは、どちらも有効で同じ順位でも、重なりに数えない（正典 v0.18。SEMANTICS SEM-HND-01）。

### 8. 列挙値の外れ

```cypher
MATCH (n:NgAction) WHERE NOT n.riskLevel IN ['LifeThreatening', 'Panic', 'Discomfort']
RETURN 'NgAction.riskLevel' AS field, n.riskLevel AS value, count(*) AS n
UNION ALL
MATCH (p:CarePreference) WHERE p.priority IS NOT NULL AND NOT p.priority IN ['High', 'Medium', 'Low']
RETURN 'CarePreference.priority' AS field, p.priority AS value, count(*) AS n
UNION ALL
MATCH (s:SupportLog) WHERE s.effectiveness IS NOT NULL AND NOT s.effectiveness IN ['Effective', 'Ineffective', 'Neutral', 'Unknown']
RETURN 'SupportLog.effectiveness' AS field, s.effectiveness AS value, count(*) AS n
UNION ALL
MATCH (r:Record) WHERE NOT r.certainty IN ['Confirmed', 'Hearsay', 'SelfReport', 'Inference', 'Unspecified']
RETURN 'Record.certainty' AS field, r.certainty AS value, count(*) AS n
```

値の一覧は正典（`personal_schema()` の `enums`）が正。ここに写した値とずれたら、正典に合わせて直す。

### 9. 失効（未確定の失効の案・終わりの日が近いもの・失効したもの）

```cypher
MATCH (c:Client) WHERE c.status = 'Active'
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (ch:ChangeProposal {status: 'Pending'})-[:ABOUT]->(c)
WITH c, today, count(ch) AS pendingChanges, min(ch.registeredAt) AS oldestChange
OPTIONAL MATCH (c)-[:MUST_AVOID]->(n:NgAction) WHERE n.status = 'Active' AND n.validTo IS NOT NULL
WITH c, today, pendingChanges, oldestChange,
     sum(CASE WHEN n.validTo IS NOT NULL AND n.validTo < today THEN 1 ELSE 0 END) AS ngExpired,
     sum(CASE WHEN n IS NOT NULL AND NOT (n.validTo IS NOT NULL AND n.validTo < today)
                   AND n.validTo < today + duration({days: $days}) THEN 1 ELSE 0 END) AS ngEndingSoon
OPTIONAL MATCH (c)-[:REQUIRES]->(p:CarePreference) WHERE p.status = 'Active' AND p.validTo IS NOT NULL
WITH c, pendingChanges, oldestChange, ngExpired, ngEndingSoon,
     sum(CASE WHEN p.validTo IS NOT NULL AND p.validTo < today THEN 1 ELSE 0 END) AS cpExpired,
     sum(CASE WHEN p IS NOT NULL AND NOT (p.validTo IS NOT NULL AND p.validTo < today)
                   AND p.validTo < today + duration({days: $days}) THEN 1 ELSE 0 END) AS cpEndingSoon
WHERE pendingChanges > 0 OR ngExpired > 0 OR ngEndingSoon > 0 OR cpExpired > 0 OR cpEndingSoon > 0
RETURN c.displayCode AS code, pendingChanges, oldestChange, ngExpired, ngEndingSoon, cpExpired, cpEndingSoon
ORDER BY code
```

- `pendingChanges`：**未確定の失効の案**と、未確定の取り消しの案（どちらも変更の案 `ChangeProposal`。ID は `CHP-…`）の数。承認されるまで、対象の禁忌・推奨ケアは今までどおり有効。たまっていれば、職員に承認・差し戻しを促す（`review_item`）
- `ngEndingSoon`・`cpEndingSoon`：**終わりの日が近い**もの（今日から `$days` 日のうちに終わりの日が来る、有効な禁忌・推奨ケア）。終わった後も続くのかを職員が確かめる
- `ngExpired`・`cpExpired`：**失効した禁忌**・失効した推奨ケアの数。有効な禁忌が 0 件になった本人は、照会 2 にも出る（失効の後の確認があるかを見る）
- 終わりの日は当日まで有効で、翌日から失効（「今日」は日本の日付）

### 10. 取り消しの後（SEMANTICS SEM-WDR-01）

取り消しは「そもそも事実でなかったもの」（取り違え・別人の書面・読み違い）を外す操作。外したものの中身は、どの照会でも出さない。数と仮名だけを出す。

**(a) 同じ書面から入った記録が残っている本人。** 記録は引用ごとに一件なので、別人の書面を一件取り消しても、同じ書面から入ったほかの記録は残る。

```cypher
MATCH (r:Record {status: 'Inactive'})-[:ABOUT]->(c:Client)
WHERE r.documentHash IS NOT NULL
  AND EXISTS { (a:AuditLog)-[:AUDIT_FOR]->(r) WHERE a.action = 'Inactivate' }
MATCH (o:Record)-[:ABOUT]->(c)
WHERE o.documentHash = r.documentHash AND o.status IN ['Active', 'Pending']
RETURN c.displayCode AS code, count(DISTINCT r) AS withdrawnRecords, count(DISTINCT o) AS leftRecords,
       count(DISTINCT CASE WHEN o.status = 'Pending' THEN o END) AS leftPending
ORDER BY code
```

返った本人は「取り消した記録と同じ書面から入った記録が、n 件残っている（うち未確定 m 件）」と書く。別人の書面なら、残りも一件ずつ取り消す（未確定は差し戻す）。同じ書面の中の一か所だけの読み違いなら、残してよい。どちらかは職員が決める。

**(b) 最近取り消した禁忌**（`$days` 日のうち。危険度ごとの件数。中身は出さない）。取り消しを間違えたことに、早く気付くための点検。

```cypher
MATCH (c:Client)--(n)<-[:AUDIT_FOR]-(a:AuditLog)
WHERE a.action = 'Inactivate' AND a.targetLabel = 'NgAction' AND n.status = 'Inactive' AND a.at >= datetime({timezone: 'Asia/Tokyo'}) - duration({days: $days})
RETURN c.displayCode AS code, n.riskLevel AS riskLevel, count(DISTINCT n) AS withdrawn, max(a.at) AS lastWithdrawnAt
ORDER BY code, riskLevel
```

「生命に関わる」の取り消しがあれば、報告の初めに書く。**取り消しを間違えたとき**：戻す道具は無い。取り消したものの中身は、管理者が端末で読める（`uv run python scripts/review_proposals.py show --id NGA-…`。理由は `list --withdrawn`）。中身を読んで、案を出し直し、承認する。禁忌・推奨ケアだけを取り消したときは、根拠の記録が有効なので、その記録の ID を根拠に事実だけを足す（narrative-extractor の「既にある記録を根拠に、事実だけを足す」）。記録ごと取り消したときは、原文から出し直す。出し直すまで、緊急時にも出ない。

**(c) 終わりの日があるのに、有効な失効の案が無い禁忌・推奨ケア。** 終わりの日（`validTo`）は、承認済みの失効の案からだけ決まる。合わないものは、管理者が確かめる。

```cypher
MATCH (c:Client)-[:MUST_AVOID|REQUIRES]->(n)
WHERE n.status = 'Active' AND n.validTo IS NOT NULL
  AND NOT EXISTS { (:ChangeProposal {kind: 'Expire', status: 'Active'})-[:TARGETS]->(n) }
RETURN c.displayCode AS code, labels(n)[0] AS label, count(n) AS validToWithoutProposal
ORDER BY code
```

### 11. 本人に結ばれていない記録

```cypher
MATCH (r:Record)
WHERE r.status IN ['Active', 'Pending'] AND NOT EXISTS { (r)-[:ABOUT]->(:Client) }
RETURN r.status AS status, count(r) AS recordsWithoutPerson
ORDER BY status
```

どの本人にも結ばれていない（`ABOUT` の無い）、有効か未確定の記録の数。今の受付からは入らないが、前の試験などで入ったものが残っていることがある。取り消しも廃棄も、本人を手がかりにするので、こうした記録には届かない。

```cypher
MATCH (n)-[:EVIDENCED_BY]->(er:Record)
WHERE (n:NgAction OR n:CarePreference OR n:Condition OR n:Wish OR n:LifeHistory OR n:CareRole OR n:Certificate
       OR n:PublicAssistance OR n:SupportLog OR n:Involvement OR n:Residence)
  AND n.status IN ['Active', 'Pending'] AND er.status IN ['Active', 'Pending']
OPTIONAL MATCH (er)-[:ABOUT]->(c:Client)
WITH n, count(c) AS tied
WHERE tied = 0
RETURN labels(n)[0] AS label, n.status AS status, count(n) AS factsOnRecordsWithoutPerson
ORDER BY label, status
```

本人に結ばれていない記録**だけ**を根拠にする事実の数（種類と状態ごと）。中身は出さない。1 件でもあれば「本人に結ばれていない記録が n 件、それだけを根拠にする事実が m 件（うち禁忌 k 件）。管理者が確かめる」と書く。直す道具は、まだ無い（管理者に知らせる）。

### 12. 有効な人の、未確定の続柄

```cypher
MATCH (p:Person {status: 'Active'})-[rt:RELATED_TO {status: 'Pending'}]->(c:Client)
RETURN c.displayCode AS code, count(rt) AS pendingRelations
ORDER BY code
```

既にいる人（有効な人）に後から足した続柄で、承認がまだのものの数（本人ごと）。照会 3 は人や記録などの数で、続柄の線は数えないので、ここで見る。1 件でもあれば「C-…… に、有効な人の未確定の続柄が n 本。職員が、支える人の一覧（neo4j-support-db の照会 5）でその人の ID を引き、承認の窓で確かめる」と書く。名前・続柄の中身は出さない。

### 全体の数

```cypher
MATCH (n)
WHERE n.status IS NOT NULL
RETURN labels(n)[0] AS label, n.status AS status, count(*) AS n
ORDER BY label, status
```

## 報告の形

```text
## データ品質の報告（日付）
### 要対応
- 期限：……（仮名・種類・期限）
- 安全の情報の未確認：……（仮名・どの領域）
### 注意
- 期限が未記入（要確認）：……（仮名・種類）
- 未確定：……件（いちばん古いもの：……）／根拠の無い事実／食い違い／キーパーソンの順位
- 失効：未確定の失効の案 ……件／終わりの日が近い ……件／失効した禁忌・推奨ケア ……件（仮名ごと）
- 取り消しの後：同じ書面から入った記録が残っている本人／最近取り消した禁忌（危険度ごとの件数）／有効な失効の案が無い終わりの日
### 参考
- 機関未確定・終わり方未確認／列挙値の外れ
### 次にすること（職員の操作。このスキルからは直さない）
```

## 関連スキル

`neo4j-support-db`（本人ごとの照会）、`resilience-checker`、`schedule`（定期の実行）
