---
name: provider-search
description: 事業所・機関の公開情報（名前・種別・所在・電話・提供するサービス・対象の区域）を、tsunagu-net の資源の DB から読むスキル。本人（仮名 displayCode）が関わっている機関の一覧と、同じ区域で同じサービスを出している別の事業所（代わりの候補）も示す。「事業所を探して」「近くの〇〇」「どこが使える」「代わりの事業所」「この事業所の連絡先」などの発言時に使う。読むだけ。
---

# provider-search：事業所を探す（読むだけ）

**呼ぶ言い方：**「C-…… が使える事業所を探してください」

## なぜ要るか

親が倒れたとき、今の事業所が受けられないとき、職員は「同じ区域で同じサービスを出しているところ」をすぐに知りたい。事業所の情報は公開情報なので、tsunagu-net の資源の DB にまとめて持ち、nest は読むだけにする（計画 N-27i）。

## 決まり

- **資源の側（事業所の公開情報）は MCP `nest-resource` の `read_resource_cypher` で読む**（下の ```` ```cypher-resource ```` の照会）。tsunagu-net の正典 §5 のとおりで、nest からは書かない
- **本人の側（誰がどこに関わっているか）は MCP `nest-personal` の `read_personal_cypher` で読む**（下の ```` ```cypher ```` の照会）。本人は仮名（`displayCode`）で呼ぶ
- 二つの DB はまたげない。本人の側で関わりの `orgId` を取り、それを資源の側の照会に `$orgIds` として渡す
- 事業所の電話・所在地は公開情報なので示してよい。本人や家族の電話は、このスキルでは出さない（個人の側の包みが止める）
- **前の版の口コミ（評価・コメント）と、空き状況の更新・利用の紐付けの書き込みは、やめた。** 口コミは個人の評価を含み、正典に置き場所が無い。利用の関わり（`Involvement`）を足すのは、職員がゲートを通して行う
- **サービスを出す事業所の所在地は、拠点の側（`Service.siteAddress`）にある。** 機関の欄（`address`・`phone`・`checkedOn`）が埋まっているのは窓口の機関だけ（2026-12-23 に数えた。サービスを出す事業所 4,235 は 3 つとも空。拠点 5,203 は所在地・拠点の名前がすべて埋まっている）。事業所の所在地は `sites` から示す。所在地が 2 つ以上の事業所（228 件）は、省かず全部示す
- **情報の時点を必ず示す。** 確かめた日（`checkedOn`）があれば「確かめた日」。空なら、取り込み元から取得した日（`retrievedAt` の日付）を「取り込み元から取得した日」として示す。この二つは書き分ける（取得した日は、誰かが確かめた日ではない）。古ければ「今の情報かを確かめてから」と添える
- **電話が空（`phone` が無い）なら「電話はこの DB に無い。WAM NET などの公表情報で調べる」と書く。**「電話で確かめる」とだけ書いて終わらせない
- 空き状況はこの DB に無い。事業所に確かめる

## 照会

### 1. 名前で探す（資源の側。`$name` は名前の一部）

```cypher-resource
MATCH (o:Organization)
WITH o, replace(replace(normalize(o.name, NFKC), ' ', ''), '　', '') AS own, replace(replace(normalize($name, NFKC), ' ', ''), '　', '') AS wanted
OPTIONAL MATCH (o)-[:HAS_NAME]->(x:OrgName)
WITH o, own, wanted, collect(replace(replace(normalize(x.name, NFKC), ' ', ''), '　', '')) AS aliases
WHERE own CONTAINS wanted OR any(a IN aliases WHERE a CONTAINS wanted)
OPTIONAL MATCH (o)-[:IMPORTED_BY]->(run:ImportRun)
WITH o, toString(max(run.retrievedAt)) AS retrievedAt
ORDER BY CASE o.status WHEN 'Active' THEN 0 ELSE 1 END, o.name, o.orgId
WITH collect({orgId: o.orgId, name: o.name, kind: o.kind, status: o.status, checkedOn: o.checkedOn,
              retrievedAt: retrievedAt}) AS found
RETURN size(found) AS total, found[0..$limit] AS organizations
```

全角・半角と空白は、照会の中でそろえる（`$name` はそのまま渡してよい）。廃止・休止の事業所も返す（後に並ぶ）。`status` が `Active` でないものは「廃止・休止の届けあり」と添える。`total` が `organizations` の数より多いときは「… 件のうち … 件」と書く。

### 2. 区域とサービスで探す（資源の側。代わりの候補もこの照会）

`$areaCode` は区域の番号、`$serviceType` はサービスの名前の一部（絞らないときは空の文字列 `''`）、`$orgIds` は候補から除く事業所（今の事業所。除かないときは `[]`）。

```cypher-resource
MATCH (a:Area {areaCode: $areaCode})
OPTIONAL MATCH (d:Area)-[:PART_OF*1..2]->(a)
WITH a, collect(DISTINCT d) AS below
OPTIONAL MATCH (a)-[:PART_OF*1..2]->(u:Area)
WITH a, below, collect(DISTINCT u) AS above, replace(replace(normalize($serviceType, NFKC), ' ', ''), '　', '') AS wanted
MATCH (o:Organization {status: 'Active'})
WHERE NOT o.orgId IN $orgIds
WITH a, below, above, wanted, o,
     EXISTS { (o)-[:LOCATED_IN]->(x:Area) WHERE x = a OR x IN below } AS located,
     EXISTS { (o)-[:SERVES]->(y:Area) WHERE y = a OR y IN below OR y IN above } AS serves
WHERE located OR serves
OPTIONAL MATCH (o)-[:PROVIDES]->(s:Service {status: 'Active'})
  WHERE replace(replace(normalize(s.serviceTypeName, NFKC), ' ', ''), '　', '') CONTAINS wanted
WITH o, located, serves, wanted, s.siteName AS siteName, s.siteAddress AS siteAddress,
     collect(CASE WHEN s IS NULL THEN NULL ELSE {service: s.serviceTypeName, capacity: s.capacity} END) AS services,
     sum(CASE WHEN replace(replace(normalize(s.serviceTypeName, NFKC), ' ', ''), '　', '') = wanted THEN 1 ELSE 0 END) AS exactHere
ORDER BY siteName, siteAddress
WITH o, located, serves, wanted,
     collect(CASE WHEN size(services) = 0 THEN NULL
                  ELSE {siteName: siteName, siteAddress: siteAddress, services: services} END) AS sites,
     sum(exactHere) AS exact
WHERE wanted = '' OR size(sites) > 0
OPTIONAL MATCH (o)-[:IMPORTED_BY]->(run:ImportRun)
WITH o, sites, exact > 0 AS exactService, toString(max(run.retrievedAt)) AS retrievedAt,
     CASE WHEN located AND serves THEN 'LocatedAndServes' WHEN located THEN 'Located' ELSE 'Serves' END AS foundBy
ORDER BY CASE WHEN exactService THEN 0 ELSE 1 END, CASE foundBy WHEN 'Serves' THEN 1 ELSE 0 END, o.name, o.orgId
WITH collect({orgId: o.orgId, name: o.name, kind: o.kind, sites: sites, exactService: exactService,
              foundBy: foundBy, address: o.address, phone: o.phone, checkedOn: o.checkedOn,
              retrievedAt: retrievedAt}) AS found
RETURN EXISTS { (:Area {areaCode: $areaCode}) } AS areaFound, size(found) AS total, found[0..$limit] AS organizations
```

- **所在（`LOCATED_IN`）を主にする。** 本人や家族が契約で選ぶ事業所（相談支援・障害福祉サービス・居宅介護支援・介護サービス）は、資源の側に区域の受け持ち（`SERVES`）を持たない（2026-12-22 に数えた。サービスを出す事業所 4,235 のうち `SERVES` を持つものは 0）。受け持ちで探すと必ず 0 件になる
- `foundBy`：`Located`（その区域か、その下の区にある）、`Serves`（その区域・上の市・下の区を受け持つ窓口）、`LocatedAndServes`（両方）。市の番号を渡すと、下の区にある事業所も返す。区の番号を渡したときは、その区にある事業所だけを返す（隣の区は、番号を変えてもう一度流す）
- **`sites` は拠点ごと**（拠点の名前 `siteName`・所在地 `siteAddress`・その拠点のサービスと定員 `services`）。当たったサービスを出す拠点が全部入る。所在地が 2 つ以上あっても省かない。拠点が複数ある事業所では、指定した区域の外の拠点が入ることもある。所在地をそのまま見せる。窓口の機関はサービスを持たないので `sites` が空で、所在地・電話は `address`・`phone` から示す
- `retrievedAt` は取り込み元から取得した日時（その事業所の取り込みのうち最も新しいもの）。日付の部分を「取り込み元から取得した日」として示す。`checkedOn`（確かめた日）があれば、そちらを先に示す
- サービスの名前は、全角・半角と空白をそろえた部分一致。`sites[].services` に当たった名前が全部入る。`exactService` が偽のものは、名前の一部が当たっただけ（「居宅介護」で「居宅介護支援」も当たる）なので、当たった名前をそのまま見せて職員に選んでもらう
- `total` が `organizations` の数より多いときは、必ず「… 件のうち … 件」と書き、`$limit` を増やすか、区域・サービスを絞るよう添える
- **`areaFound` が偽なら「区域の番号が資源の側に無い」（番号を確かめ直す）。`areaFound` が真で `total` が 0 なら「この区域・このサービスの名前では見つからなかった」。** 後のときは、下の照会でその区域にあるサービスの名前の一覧を出し、職員に選んでもらう

その区域にあるサービスの名前の一覧（`total` が 0 のとき）：

```cypher-resource
MATCH (d:Area)-[:PART_OF*0..2]->(a:Area {areaCode: $areaCode})
MATCH (o:Organization {status: 'Active'})-[:LOCATED_IN]->(d)
MATCH (o)-[:PROVIDES]->(s:Service {status: 'Active'})
RETURN s.serviceTypeName AS service, count(DISTINCT o) AS organizations
ORDER BY organizations DESC, service
```

### 3. 事業所の詳しい公開情報（資源の側。`$orgIds`）

```cypher-resource
MATCH (o:Organization)
WHERE o.orgId IN $orgIds
OPTIONAL MATCH (o)-[:PROVIDES]->(s:Service)
WHERE s.status IN ['Active', 'Pending']
WITH o, s.siteName AS siteName, s.siteAddress AS siteAddress,
     collect(CASE WHEN s IS NULL THEN NULL
                  ELSE {service: s.serviceTypeName, capacity: s.capacity, status: s.status} END) AS services
ORDER BY siteName, siteAddress
WITH o, collect(CASE WHEN size(services) = 0 THEN NULL
                     ELSE {siteName: siteName, siteAddress: siteAddress, services: services} END) AS sites
OPTIONAL MATCH (o)-[:IMPORTED_BY]->(run:ImportRun)
WITH o, sites, toString(max(run.retrievedAt)) AS retrievedAt
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, o.status AS status, o.corporateName AS corporateName,
       o.address AS address, o.phone AS phone, o.sourceUrl AS sourceUrl, o.checkedOn AS checkedOn,
       retrievedAt, sites
ORDER BY name
```

`sites`・`retrievedAt` の読み方は照会 2 と同じ（拠点ごとの所在地・サービス・定員。サービスの `status` が `Pending` なら「未確定」と添える）。`status` が `Active` でない事業所は「廃止・休止の届けがあった」と添える。渡した `orgId` のうち返らなかったものは、黙って落とさず「名前は資源の側に無い（orgId …）」と書く。

### 4. 本人の関わり（本人の側。全部を区分つきで返す）

```cypher
MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
OPTIONAL MATCH (i:Involvement)-[:CONCERNS]->(c) WHERE i.status IN ['Active', 'Pending']
OPTIONAL MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i)
OPTIONAL MATCH (q:Person)-[:HAS_INVOLVEMENT]->(i)
WITH c, today, i, collect(DISTINCT o.orgId) AS orgIds, collect(DISTINCT q.personId) AS personIds
WITH c, i, orgIds, personIds,
     CASE WHEN i IS NULL THEN NULL
          WHEN i.howEnded IN ['Lapsed', 'DeclinedByPerson', 'EndedByAgency', 'Transitioned']
               OR (i.endDate IS NOT NULL AND i.endDate < today) THEN 'Ended'
          WHEN i.startDate IS NOT NULL AND i.startDate > today THEN 'NotStarted'
          WHEN i.howEnded = 'Unknown' THEN 'UnknownEnd'
          WHEN i.endDate IS NOT NULL THEN 'ContinuingUntil' ELSE 'Continuing' END AS state,
     CASE WHEN i IS NULL THEN NULL WHEN size(orgIds) > 0 THEN 'Organization'
          WHEN size(personIds) > 0 THEN 'Person' ELSE 'Unknown' END AS holder
RETURN c.displayCode AS code, i.involvementId AS id, i.kind AS kind, i.guardianshipType AS guardianshipType,
       i.serviceTypeName AS service, i IS NOT NULL AND i.serviceTypeName IS NULL AS serviceNotRecorded,
       state, holder, orgIds, personIds, i.howEnded AS howEnded, i.startDate AS startDate, i.endDate AS endDate,
       i.status = 'Pending' AS unconfirmed
ORDER BY CASE state WHEN 'Ended' THEN 1 ELSE 0 END, kind
```

**0 行は「仮名が見つからない」。1 行で `id` が空なら「関わりの登録が 0 件」**（「関わりなし」と言い切らない）。「今日」は日本の日付（`Asia/Tokyo`）。

| `state` | 書き方 |
|---|---|
| `Continuing` | 今の関わり |
| `ContinuingUntil` | 今の関わり（終了予定あり。`endDate` を添える）。**代わりを先に探す対象** |
| `NotStarted` | 開始前（`startDate` を添える） |
| `UnknownEnd` | 終わったかどうか未確認（今の関わりに入れて、そう添える） |
| `Ended` | 終了。今の関わりと分けて、後に出す（終わり方 `howEnded` と `endDate` を添える。終わり方が `Ongoing` のままで `endDate` が昨日以前のものもここに入る） |

| `holder` | 書き方 |
|---|---|
| `Organization` | `orgIds` を照会 3 に渡して、名前と連絡先を示す |
| `Person` | 個人が担っている（個人の後見人など）。「個人（続柄と `personId` の末尾 4 字）」と書く。資源の側には無い |
| `Unknown` | 機関未確定 |

`unconfirmed` が真のものは「未確定」と書く。`serviceNotRecorded` が真の関わりは「サービス名が未記入」と出す。

### 5. 代わりの候補

1. 照会 4 の今の関わり（`Continuing`・`ContinuingUntil`・`UnknownEnd`）のうち、代わりを探すものを職員と決める。`ContinuingUntil` は先に挙げる
2. `serviceNotRecorded` が真の関わりは、**黙って飛ばさない。**「サービス名が未記入のため、代わりを探せない。サービスの名前を職員に確かめる」と書く
3. 本人の住む区域（職員に聞く）の番号を `$areaCode` に、関わりの `service` を `$serviceType` に、今の事業所の `orgIds` を `$orgIds` に入れて、照会 2 を流す。本人の側のサービスの名前は語りから入った文字なので、資源の側の名前と表記が違うことがある。`total` が 0 なら、照会 2 の下の一覧を出して職員に選んでもらう
4. **過去に終わった関わりのある事業所は、候補から除かず、印を付ける。** 候補の `orgId` が、照会 4 の `Ended` の関わりの `orgIds` にあれば、「以前の関わりあり：」に続けて、終わり方（`howEnded`）を正典（SEMANTICS）の言葉で添える。`DeclinedByPerson` は「本人・家族が断った」、`EndedByAgency` は「機関が終えた」、`Lapsed` は「途切れた」、`Transitioned` は「任意後見に移った」。`howEnded` が `Ongoing`・`Unknown` のまま終了日（`endDate`）が過ぎたものは「終了（終わり方の記入なし）」

## 示し方

```text
### 本人の今の関わり：C-……
| 種類 | サービス | 機関（名前） | 区分 | 未確定 |
### 終わった関わり（終わり方・終了日）

### 事業所の候補（区域：…／サービス：…）… 件のうち … 件
| 名前 | 種別 | 拠点の名前 | 所在地 | 当たったサービス | 定員 | 見つけ方（所在・受け持ち） | 以前の関わり | 電話 | 情報の時点 |
- 所在地は拠点ごとに 1 行ずつ書く（所在地が 2 つ以上の事業所は、行を分けて全部書く）。窓口の機関は機関の欄の所在地を書く
- 電話が空なら「電話はこの DB に無い。WAM NET などの公表情報で調べる」と書く
- 情報の時点は「確かめた日 …」か「取り込み元から取得した日 …」と書き分ける。古いものは、そう添える
- 空き状況はこの DB に無い。事業所に確かめる
- 0 件なら「この区域・この名前では見つからなかった」と書く（「無い」と言い切らない。その区域にあるサービスの名前の一覧を出す。区域を広げる、名前を変える）
- 照会 3 に渡した orgId のうち返らなかったものは「名前は資源の側に無い（orgId …）」と書く
```

## 関連スキル

`neo4j-support-db`（本人の関わり）、`resilience-checker`（親の役割の代わり）、`emergency-protocol`
