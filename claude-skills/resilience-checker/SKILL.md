---
name: resilience-checker
description: 「もし親が倒れたら」を考え、親が担っている役割（CareRole）に代わりの担い手がいるかを本人（仮名 displayCode）ごとに診断するスキル。マニフェストの第 5 の柱「親の機能移行」の中核。「レジリエンス」「親なき後」「もしもの時」「親が倒れたら」「カバー率」「バックアップ体制」「機能移行」「親の入院」「親が認知症」などの話題、parent_down のプロトコルのときに使う。読むだけ。
---

# resilience-checker：親なき後の診断

**呼ぶ言い方：**「C-…… の親が倒れたら、だれが代わるかを見てください」

## 意義

親が日々担っている役割（食事の用意・服薬・金銭の管理・送迎など）を洗い出し、それぞれに代わりの担い手がいるかを見て、支援の体制の弱いところを先に見つける（計画 N-27e）。

## 道具と決まり

- 個人の側は MCP `nest-personal` の `read_personal_cypher`、機関の名前は `nest-resource` の `read_resource_cypher`。読むだけ
- 本人は仮名（`displayCode`）で呼ぶ。人は `personId` と続柄で示す（実名・電話は包みが返さない）
- 役割の登録・代わりの担い手の結び付けは、このスキルではしない。親から聞き取った話は `narrative-extractor` の案にし、ゲートで書く
- 役割（`CareRole`）が 0 件のとき、確認（`Review`、領域 `CareRole`）が無ければ「親の担っている役割は未確認」と出す。「役割なし」と書かない。取り消した役割（根拠の記録ごと取り消されたもの。SEMANTICS SEM-WDR-01）は照会に出ず、数だけを出す
- 照会は絞らずに全部返し、区分（`state`・`performerState`・`verdict`）を付ける。区分は照会が返した値をそのまま使い、読み替えない
- 未確定（`status` が `Pending`）の役割・人・関わりには「未確定」と添える

## 形（正典 v0.9 §4.3）

```text
(Person 親など)-[:PERFORMS {since, until}]->(CareRole {name, frequency, priority, note})-[:ROLE_FOR]->(Client)
(CareRole)-[:CAN_BE_PERFORMED_BY]->(Person) または (Involvement：機関の関わり)
```

担い手（`PERFORMS`）は人からしか張れない。

## 手順

1. 照会 1 で、親（続柄 `Parent`）の状況と、登録済みの役割の件数を見る。0 行なら「その仮名の本人は見つからない」と書いて止まる
2. 照会 2 で、役割ごとの今の担い手・代わりの担い手・判定を見る
3. 照会 3 で、役割の確認の状況を見る。**役割の件数にかかわらず必ず流す**
4. 判定は照会 2 の `verdict` をそのまま使う
   - ✅ **代わりあり**（`Covered`）：有効な代わりが一つ以上
   - ⚠️ **要確認**（`NeedsCheck`）：有効な代わりは無く、要確認の代わりがある
   - 🚨 **代わりなし**（`NotCovered`）：上のどちらでもない。代わりの登録が無い場合と、登録はあるが終了・無効・今の担い手と同じ人だけの場合がある
   - 頻度が足りるか（毎日の役割を週 1 の関わりで代われるか）は、DB から決めない。職員に確かめるよう書く
5. **カバー率 ＝ 代わりありの役割の数 ÷ 登録済みの役割の数**。要確認は代わりありに数えない。「登録済みの役割 … 件のうち」と必ず添える（登録されていない役割は数に入らない）。未確定の役割が入っていれば、その件数も添える
6. **親が担っている役割と、親以外が担っている役割を書き分ける**（照会は変えず、照会 1・2 の結果から読む）。照会 1 の `parents` のうち `state` が `Continuing`・`ContinuingUntil` の人を「今の親」とし、照会 2 の `performers` のうち `state` が `Continuing`・`ContinuingUntil` の人（今の担い手）の `personId` と突き合わせる
   - 今の担い手に今の親が一人もいない役割（`performerState` が `Performed`）は、今の担い手の添え書き（`note`）で書き分ける。**親かどうか分からない人を「親以外」と書かない**
     - 今の担い手に `note` が空の人（続柄が登録されていて、親の続柄が無い人）が一人以上いるとき：「親以外が担っている。親が倒れても続けられる見込み」と添える。根拠にしたその人の続柄（`relations`）が未確定（`Pending`）だけなら「続柄は未確定」と添える
     - 今の担い手が `NoRelation`（続柄の登録なし）・`ParentRelationEnded`（親の続柄が終了か無効）の人だけのとき：「担い手が親かどうか確かめられていない（要確認）」と書く。見込みは書かない
     - どちらのときも、判定（`verdict`）はそのまま書く（その担い手が担えなくなったときの代わりの有無を表す）
   - **親が担っている役割の件数（今の担い手に今の親がいる役割の数）を、カバー率とは別に必ず書く。** 0 件なら「親が担っている役割の登録なし（聞き取りがまだの可能性）」と書く。「親は何も担っていない」と書かない
   - その後に、「親かどうか未確認の役割 … 件」（上の「担い手が親かどうか確かめられていない（要確認）」の役割の数）を、1 件以上のときだけ書く
7. 代わりなしの役割は、照会 2 の順（優先度 `priority` の高い順）に並べ、次の手を職員と相談する。事業所の候補は `provider-search`（資源の側。同じ区域で同じサービスを出している事業所）で探す

### 区分の読み方

親の状況（照会 1 の `parents[].state`）：

| 値 | 書き方 |
|---|---|
| `Continuing` | 続いている |
| `ContinuingUntil` | 続いている（終了予定あり。`until` の日付を添える） |
| `Ended` | 終了（`until` が昨日以前。日付を添える） |
| `EndedNoDate` | 終了（日付の記入なし）。続柄は無効（`Inactive`）で、終了日が書かれていない |
| `InactiveFutureEnd` | 続柄は無効だが終了日は今日か先の日付（要確認。`until` の日付を添える） |

`rejectedParents` は、人も続柄も無効で終了日の無い親の続柄（却下とみられる）の件数。中身は出さず、「無効の親の続柄 … 件（却下とみられる）」と件数だけ書く。

今の担い手（照会 2 の `performerState`）：

| 値 | 書き方 |
|---|---|
| `Performed` | 今の担い手あり（`performers` のうち `Continuing`・`ContinuingUntil` の人） |
| `PerformerRelationEnded` | 担い手の続柄が終了（`PERFORMS` の終了日が未記入。要確認）。今の担い手に数えない |
| `NoCurrentPerformer` | 今の担い手なし（登録された担い手は終了・無効・開始前だけ） |
| `NotRecorded` | 今の担い手の登録なし。「誰もしていない」と書かない |

担い手ごとの区分（`performers[].state`）と添え書き（`performers[].note`）。`relations` はその人の本人との続柄（`kind`・`status`・`since`・`until`）：

| `state` | 今の担い手に数えるか | 書き方 |
|---|---|---|
| `Continuing` | 数える | 担い手 |
| `ContinuingUntil` | 数える | 担い手（終了予定あり。`until` の日付を添える） |
| `RelationEnded` | 数えない | 担い手の続柄が終了（`PERFORMS` の終了日が未記入。要確認）。本人との続柄がすべて終了か無効 |
| `NotStarted` | 数えない | 開始前（`since` の日付を添える） |
| `Ended` | 数えない | 終了（`until` が昨日以前） |
| `Invalid` | 数えない | 無効（却下か終了かは不明） |

| `note` | 書き方 |
|---|---|
| `NoRelation` | 続柄の登録なし（担い手には数える） |
| `ParentRelationEnded` | 要確認：親の続柄は終了か無効で、ほかの続柄が残っている |

代わりの人（照会 2 の `people[].state`）。同じ人に続柄が複数あっても一人として返る：

| 値 | 判定での扱い | 書き方 |
|---|---|---|
| `Valid` | 有効 | 代わり |
| `Parent` | 要確認 | 代わりも親 |
| `ParentRelationEnded` | 要確認 | 親の続柄が終了か無効（ほかの続柄は有効） |
| `Pending` | 要確認 | 未確定 |
| `NotStarted` | 要確認 | 開始前（続柄の `since` が明日以降。日付を添える） |
| `NoRelation` | 要確認 | 本人との続柄の登録なし |
| `SameAsPerformer` | 数えない | 今の担い手と同じ人（代わりから除いた） |
| `RelationEnded` | 数えない | 以前の代わりは終了（続柄の `until` が昨日以前） |
| `RelationInactive` | 数えない | 続柄が無効（終了日の記入なし。`until` が今日か先の日付なら、その日付を添えて要確認） |
| `Invalid` | 数えない | 無効（却下か終了かは不明） |

`people[].plannedEnds` が空でなければ、「終了予定あり」とその日付を添える（続いている続柄の、今日か先の日付の `until`。その日までは続く）。

代わりの関わり（照会 2 の `involvements[].state`）：

| 値 | 判定での扱い | 書き方 |
|---|---|---|
| `Valid` | 有効 | 代わり（`endDate` が今日か先の日付なら「終了予定あり」と添える） |
| `NotStarted` | 要確認 | 開始前（`startDate` が明日以降。日付を添える） |
| `UnknownEnd` | 要確認 | 終わり方が未確認 |
| `Pending` | 要確認 | 未確定 |
| `Ended` | 数えない | 以前の代わりは終了（終わり方 `howEnded` か、`endDate` が昨日以前） |
| `Invalid` | 数えない | 無効（却下か終了かは不明） |

代わりなしの役割には、`endedSubstitutes`（終了と分かる代わりの数）が 1 以上なら「以前の代わりは終了」、`invalidSubstitutes` が 1 以上なら「無効の代わりあり（却下か終了かは不明）」、`sameAsPerformer` が 1 以上なら「今の担い手と同じ人が代わりに登録されている」と添える。

## 照会

「今日」は日本の日付（`Asia/Tokyo`）で決める。

### 1. 親の状況と、登録済みの役割の件数

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (parent:Person)-[rt:RELATED_TO {kind: 'Parent'}]->(c)
WITH c, parent, rt,
     CASE WHEN parent IS NULL THEN null
          WHEN rt.until IS NOT NULL AND rt.until < today THEN 'Ended'
          WHEN rt.status = 'Inactive' AND parent.status = 'Inactive' AND rt.until IS NULL THEN 'Rejected'
          WHEN rt.status = 'Inactive' AND rt.until IS NOT NULL THEN 'InactiveFutureEnd'
          WHEN rt.status = 'Inactive' THEN 'EndedNoDate'
          WHEN rt.until IS NOT NULL THEN 'ContinuingUntil'
          ELSE 'Continuing' END AS state
WITH c,
     collect(CASE WHEN state IS NULL OR state = 'Rejected' THEN null
                  ELSE {personId: parent.personId, state: state, status: rt.status, personStatus: parent.status,
                        since: rt.since, until: rt.until} END) AS parents,
     sum(CASE WHEN state = 'Rejected' THEN 1 ELSE 0 END) AS rejectedParents
OPTIONAL MATCH (r:CareRole)-[:ROLE_FOR]->(c)
RETURN c.displayCode AS code, parents, rejectedParents,
       sum(CASE WHEN r.status IN ['Active', 'Pending'] THEN 1 ELSE 0 END) AS roles,
       sum(CASE WHEN r.status = 'Pending' THEN 1 ELSE 0 END) AS pendingRoles,
       sum(CASE WHEN r.status = 'Inactive' THEN 1 ELSE 0 END) AS inactiveRoles
```

`roles` は登録済み（`Active`・`Pending`）の役割の件数、`pendingRoles` はそのうち未確定の件数、`inactiveRoles` は無効の役割の件数（診断に入れない。件数だけ書く）。

### 2. 役割ごとの今の担い手・代わりの担い手・判定

```cypher
MATCH (r:CareRole)-[:ROLE_FOR]->(c:Client {displayCode: $code})
WHERE r.status IN ['Active', 'Pending']
WITH r, c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (doer:Person)-[pf:PERFORMS]->(r)
OPTIONAL MATCH (doer)-[dr:RELATED_TO]->(c)
WITH r, c, today, doer, pf,
     collect(CASE WHEN dr IS NULL THEN null
                  ELSE {kind: dr.kind, status: dr.status, since: dr.since, until: dr.until} END) AS drelations,
     count(dr) AS drels,
     sum(CASE WHEN dr.status IN ['Active', 'Pending'] AND (dr.until IS NULL OR dr.until >= today) THEN 1 ELSE 0 END) AS dlive,
     sum(CASE WHEN dr.kind = 'Parent' AND (dr.status = 'Inactive' OR dr.until < today) THEN 1 ELSE 0 END) AS dgoneParents
WITH r, c, today, doer, pf, drelations,
     CASE WHEN doer IS NULL THEN null
          WHEN pf.until IS NOT NULL AND pf.until < today THEN 'Ended'
          WHEN doer.status = 'Inactive' THEN 'Invalid'
          WHEN pf.since IS NOT NULL AND pf.since > today THEN 'NotStarted'
          WHEN drels > 0 AND dlive = 0 THEN 'RelationEnded'
          WHEN pf.until IS NOT NULL THEN 'ContinuingUntil'
          ELSE 'Continuing' END AS dstate,
     CASE WHEN doer IS NULL THEN null
          WHEN drels = 0 THEN 'NoRelation'
          WHEN dlive > 0 AND dgoneParents > 0 THEN 'ParentRelationEnded'
          ELSE null END AS dnote
WITH r, c, today,
     collect(CASE WHEN doer IS NULL THEN null
                  ELSE {personId: doer.personId, state: dstate, note: dnote, status: doer.status, since: pf.since, until: pf.until,
                        relations: drelations} END) AS performers,
     collect(DISTINCT CASE WHEN dstate IN ['Continuing', 'ContinuingUntil'] THEN doer.personId END) AS currentIds,
     count(pf) AS performerLinks,
     sum(CASE WHEN dstate = 'RelationEnded' THEN 1 ELSE 0 END) AS relationEndedPerformers
WITH r, c, today, performers, currentIds,
     CASE WHEN size(currentIds) > 0 THEN 'Performed'
          WHEN performerLinks = 0 THEN 'NotRecorded'
          WHEN relationEndedPerformers > 0 THEN 'PerformerRelationEnded'
          ELSE 'NoCurrentPerformer' END AS performerState
OPTIONAL MATCH (r)-[:CAN_BE_PERFORMED_BY]->(p:Person)
WITH DISTINCT r, c, today, performers, currentIds, performerState, p
OPTIONAL MATCH (p)-[rt:RELATED_TO]->(c)
WITH r, c, today, performers, currentIds, performerState, p,
     collect(CASE WHEN rt IS NULL THEN null
                  ELSE {kind: rt.kind, status: rt.status, since: rt.since, until: rt.until} END) AS relations,
     collect(CASE WHEN rt.status IN ['Active', 'Pending'] AND rt.until >= today THEN rt.until END) AS plannedEnds,
     count(rt) AS rels,
     sum(CASE WHEN rt.until IS NOT NULL AND rt.until < today THEN 1 ELSE 0 END) AS endedRels,
     sum(CASE WHEN rt.status = 'Active' AND (rt.until IS NULL OR rt.until >= today) AND (rt.since IS NULL OR rt.since <= today)
              THEN 1 ELSE 0 END) AS activeRels,
     sum(CASE WHEN rt.status = 'Pending' AND (rt.until IS NULL OR rt.until >= today) AND (rt.since IS NULL OR rt.since <= today)
              THEN 1 ELSE 0 END) AS pendingRels,
     sum(CASE WHEN rt.status IN ['Active', 'Pending'] AND (rt.until IS NULL OR rt.until >= today) AND rt.since > today
              THEN 1 ELSE 0 END) AS futureRels,
     sum(CASE WHEN rt.kind = 'Parent' AND rt.status IN ['Active', 'Pending'] AND (rt.until IS NULL OR rt.until >= today)
              THEN 1 ELSE 0 END) AS parentRels,
     sum(CASE WHEN rt.kind = 'Parent' AND (rt.status = 'Inactive' OR rt.until < today) THEN 1 ELSE 0 END) AS goneParentRels
WITH r, c, today, performers, performerState, p, relations, plannedEnds,
     CASE WHEN p IS NULL THEN null
          WHEN p.personId IN currentIds THEN 'SameAsPerformer'
          WHEN p.status = 'Inactive' THEN 'Invalid'
          WHEN rels = 0 THEN 'NoRelation'
          WHEN activeRels + pendingRels + futureRels = 0 AND endedRels > 0 THEN 'RelationEnded'
          WHEN activeRels + pendingRels + futureRels = 0 THEN 'RelationInactive'
          WHEN p.status = 'Pending' OR (activeRels = 0 AND pendingRels > 0) THEN 'Pending'
          WHEN activeRels = 0 THEN 'NotStarted'
          WHEN parentRels > 0 THEN 'Parent'
          WHEN goneParentRels > 0 THEN 'ParentRelationEnded'
          ELSE 'Valid' END AS pstate
WITH r, today, performers, performerState,
     collect(CASE WHEN p IS NULL THEN null
                  ELSE {personId: p.personId, state: pstate, status: p.status, relations: relations,
                        plannedEnds: plannedEnds} END) AS people,
     sum(CASE WHEN pstate = 'Valid' THEN 1 ELSE 0 END) AS validPeople,
     sum(CASE WHEN pstate IN ['Parent', 'ParentRelationEnded', 'Pending', 'NotStarted', 'NoRelation'] THEN 1 ELSE 0 END) AS checkPeople,
     sum(CASE WHEN pstate = 'RelationEnded' THEN 1 ELSE 0 END) AS endedPeople,
     sum(CASE WHEN pstate IN ['Invalid', 'RelationInactive'] THEN 1 ELSE 0 END) AS invalidPeople,
     sum(CASE WHEN pstate = 'SameAsPerformer' THEN 1 ELSE 0 END) AS samePeople
OPTIONAL MATCH (r)-[:CAN_BE_PERFORMED_BY]->(i:Involvement)
WITH DISTINCT r, today, performers, performerState, people, validPeople, checkPeople, endedPeople, invalidPeople, samePeople, i
OPTIONAL MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i)
WITH r, today, performers, performerState, people, validPeople, checkPeople, endedPeople, invalidPeople, samePeople, i,
     collect(DISTINCT o.orgId) AS orgIds
WITH r, performers, performerState, people, validPeople, checkPeople, endedPeople, invalidPeople, samePeople, i, orgIds,
     CASE WHEN i IS NULL THEN null
          WHEN i.howEnded IN ['Lapsed', 'DeclinedByPerson', 'EndedByAgency', 'Transitioned']
               OR (i.endDate IS NOT NULL AND i.endDate < today) THEN 'Ended'
          WHEN i.status = 'Inactive' THEN 'Invalid'
          WHEN i.startDate IS NOT NULL AND i.startDate > today THEN 'NotStarted'
          WHEN i.howEnded = 'Unknown' THEN 'UnknownEnd'
          WHEN i.status = 'Pending' THEN 'Pending'
          ELSE 'Valid' END AS istate
WITH r, performers, performerState, people, validPeople, checkPeople, endedPeople, invalidPeople, samePeople,
     collect(CASE WHEN i IS NULL THEN null
                  ELSE {involvementId: i.involvementId, state: istate, kind: i.kind, service: i.serviceTypeName,
                        howEnded: i.howEnded, status: i.status, startDate: i.startDate, endDate: i.endDate,
                        orgIds: orgIds} END) AS involvements,
     sum(CASE WHEN istate = 'Valid' THEN 1 ELSE 0 END) AS validInvolvements,
     sum(CASE WHEN istate IN ['NotStarted', 'UnknownEnd', 'Pending'] THEN 1 ELSE 0 END) AS checkInvolvements,
     sum(CASE WHEN istate = 'Ended' THEN 1 ELSE 0 END) AS endedInvolvements,
     sum(CASE WHEN istate = 'Invalid' THEN 1 ELSE 0 END) AS invalidInvolvements
RETURN r.careRoleId AS id, r.name AS role, r.frequency AS frequency, r.priority AS priority, r.status AS status,
       performerState, performers, people, involvements,
       CASE WHEN validPeople + validInvolvements > 0 THEN 'Covered'
            WHEN checkPeople + checkInvolvements > 0 THEN 'NeedsCheck'
            ELSE 'NotCovered' END AS verdict,
       endedPeople + endedInvolvements AS endedSubstitutes,
       invalidPeople + invalidInvolvements AS invalidSubstitutes,
       samePeople AS sameAsPerformer
ORDER BY CASE r.priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, role, r.careRoleId
```

機関の名前（`involvements[].orgIds` をまとめて渡す）：

```cypher-resource
MATCH (o:Organization)
WHERE o.orgId IN $orgIds
RETURN o.orgId AS orgId, o.name AS name
```

渡した `orgId` のうち返らなかったものは、「名前は資源の側に無い（orgId …）」と書く。黙って省かない。

### 3. 確認の状況（役割の件数にかかわらず必ず流す）

```cypher
MATCH (c:Client {displayCode: $code})
UNWIND ['CareRole'] AS domain
OPTIONAL MATCH (v:Review {domain: domain})-[:ABOUT]->(c) WHERE v.status = 'Active'
WITH c, domain, max(v.reviewedAt) AS lastReviewedAt, collect(DISTINCT v.informantKind) AS informantKinds
OPTIONAL MATCH (c)--(t)<-[:AUDIT_FOR]-(a:AuditLog)
  WHERE a.action = 'Inactivate' AND t.status = 'Inactive' AND (a.targetLabel = domain)
WITH c, domain, lastReviewedAt, informantKinds, count(DISTINCT t) AS items, max(a.at) AS itemsAt
WITH domain, lastReviewedAt, informantKinds, items AS withdrawn, itemsAt AS lastWithdrawnAt
RETURN domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt,
       lastReviewedAt IS NOT NULL AND (lastWithdrawnAt IS NULL OR lastReviewedAt > lastWithdrawnAt) AS confirmed
```

`confirmed` が偽なら「役割の洗い出しは未確認」と書く（`lastReviewedAt` が空のとき、または取り消しより後の確認が無いとき）。取り消した役割があれば「未確認（取り消した役割が n 件）」と数だけ添える。

`confirmed` が真の領域だけ、0 件のときに「確認済み（0 件）」と言える。時刻を自分で比べず、`confirmed` で決める。取り消しの読み方（SEMANTICS SEM-WDR-01）：

- `withdrawn` は、その領域で取り消したもの（そもそも事実でなかったと職員が承認したもの。取り違え・別人の書面・読み違い）の数。**取り消したものの中身は、どの照会でも出さない**。数だけを出す
- 取り消しがあった領域（`withdrawn` が 1 以上）で有効なものが 0 件のときは、取り消しより後の確認（`reviewedAt` が `lastWithdrawnAt` より後）が無ければ「未確認（取り消した役割が n 件）」と出す。同じ時刻・前の確認は数えない
- `withdrawn` が 0 でも、`confirmed` が偽なら「未確認」（確認の記録が取り消されて、残っていないことがある）
- この照会は、禁忌の理由（`reason`）を読む照会と分けて流す（照会口は、操作の記録と `reason` が同じ文にあると止める）

役割が登録されていても、洗い出しが済んでいるとは限らない。

## 報告の形

```text
## 親なき後の診断：C-……
### 親の状況（続柄と人の ID。記録にあることだけ。終了・終了予定は日付を添える。無効の親の続柄は件数だけ）
### 役割の確認の状況（最後に確かめた日と、誰から聞いたか。無ければ「役割の洗い出しは未確認」）
### 親が担っている役割：… 件（登録済みの役割 … 件のうち。0 件なら「親が担っている役割の登録なし（聞き取りがまだの可能性）」）。親かどうか未確認の役割 … 件（1 件以上のときだけ）
### 役割ごとの代わり
| 役割 | 頻度 | 優先度 | 今の担い手（親がいなければ「親以外が担っている。親が倒れても続けられる見込み」か「担い手が親かどうか確かめられていない（要確認）」。続柄が未確定なら「続柄は未確定」） | 代わり | 判定 |
### カバー率：…%（登録済みの役割 … 件のうち、代わりあり … 件。要確認 … 件は数えていない。未確定の役割 … 件を含む）
### 🚨 代わりなしの役割（優先度の順。以前の代わりは終了・無効の代わりあり・今の担い手と同じ人、を添える）
### 次にすること（職員と相談。頻度が足りるかの確認を含む）
```

聞き取りでよく出る役割の例（登録の案を作るときの手がかり。DB に無いものを足して書かない）：食事の用意、服薬、金銭の管理、送迎、入浴、パニックのときの対応、身の回り、見守り。

## Parent Down のプロトコル

親の入院・死亡・認知症の知らせ（`manifesto/protocols/parent_down.md`）では、`emergency-protocol` の照会 1 を先に流し、その後このスキルで代わりなしの役割を出す。

## 関連スキル

`emergency-protocol`、`neo4j-support-db`、`ecomap-generator`（支える人の図）、`provider-search`（代わりの事業所の候補）
