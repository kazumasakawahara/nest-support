# nest-support 意味の文書（SEMANTICS）

正典 `docs/SCHEMA.md` が扱わない、業務上の意味・運用の規則・列挙値の日本語の表示名を置く（正典 §1、ADR-001 D1）。
列挙値の日本語の表示名は末尾の節（N-27）。ほかに担当機関の推定（計画 N-24a）、任意後見・任意代理（台帳 G-62）、記録の書き方と読み取り（台帳 G-42・G-52）の節。

## 担当機関の推定（N-24a。2026-11-05 河原さんの指示）

語りの「区役所の窓口で」のように機関の名前が無い言及に、本人の住所の区で絞った資源の側の機関の候補を添え、
Claude が確度 `Inference` の関わり（`Involvement`）の案を作れるようにする。埋め込み（文の近さ）は使わない。選ぶ根拠は住所。

### SEM-AREA-01 住所から団体コード（区）を出す

- ゲートが `Residence` を登録するとき、住所の文から 6 桁の団体コードを出して `areaCode` に持つ（`nest/area_code.py`）。依頼に `areaCode` があって住所から出した値と違えば止める
- 手元だけで出す。住所の文を外（ジオコーディングなど）に送らない
- 住所を Unicode の NFKC にそろえ、空白を除き、先頭の「福岡県」を外してから、表の名前（「北九州市小倉北区」「遠賀郡芦屋町」「芦屋町」など）が**住所の先頭に一致する**もののうち、いちばん長いものを採る
- 一致しなければ空。区の名前だけ（「小倉北区…」）・町名だけからは推測しない。空なら推定は機関未確定に倒す

**表の出どころと版**

| 項目 | 値 |
|---|---|
| ファイル | `nest/data/area-codes-kitakyushu-2026-10-25.json`（40 行） |
| 出どころ | 総務省「都道府県コード及び市区町村コード」令和6年1月1日現在（https://www.soumu.go.jp/denshijiti/code.html ） |
| 写し元 | tsunagu-net の `docs/reference/area-codes-kitakyushu-2026-10-25.json`（コミット `74ac35a`。読むだけ。変えずにそのまま写した） |
| 指紋（SHA-256） | `a7700fd45f8e7811964531344bcf0584022de9c6b7fde0f02df6212fa7e291db`（`nest/area_code.py` が読むたびに確かめる） |
| 範囲 | 北九州市と 7 区、近隣の市町村（tsunagu-net の ADR-001 D10 の範囲と、その表にある近隣） |

範囲の外の住所は空になる（機関未確定）。範囲を広げるときは表を差し替え、指紋とこの節を同時に直す。

### SEM-AREA-02 どの住所で推定するか

- 過去の言及は、言及の時期（記録の `aboutDate`）に住んでいた住所（`since` ≦ 時期 ＜ `until`）の区で推定する
- 当時の住所が記録に無いとき（`since` が空のものは当時の住所に数えない）は、今の住所（`until` が空のもの）で推定し、「今の住所で推定した」旨を案の注記（点検の結果の `notes`）に書く。職員は承認の前にそれを見る。DB には、関わりの推定の根拠（`inferenceBasis`。正典 v0.6 §4.5）として `CurrentResidenceArea` を残す。当時の住所で推定したときは `ResidenceAreaAtTheTime`。住所と区のコードは残さない（台帳 G-57）
- 言及の時期が分からないときも、今の住所で推定し、その旨を書く
- 今の住所が無い・二つある・区が出ていないときは、候補を出さない（機関未確定）
- 使う住所は承認済み（`status: Active`）のものだけ

### SEM-AREA-03 候補の絞り方

- 資源の側で、その区と、`PART_OF` で上にある市を `SERVES` で担当する機関のうち、`status: Active` で、種類が次の相談窓口のもの（2026-11-05 河原さん。台帳 G-57）。種類の値は tsunagu-net の `orgKind`（SEMANTICS ENU-14）の名前のまま
  - いつも候補にする 7 つ：`DisabilityDivision`・`HardshipSupportDesk`・`WelfareOffice`・`BasicConsultationCenter`・`MentalHealthDesk`・`SocialWelfareCouncil`（日常生活自立支援事業。お金の安全に直結するため）・`GuardianshipCenter`（後見制度の相談の窓口として）
  - 本人の年齢で足す種類は SEM-AREA-05。合わせて最大 10
  - 候補にしない：`CareInsuranceDivision`（ENU-14 では本庁の介護保険課で、施設での高齢者虐待の対応と事業所への指導の課。個人の相談窓口ではない）、`DisabilityServiceSupervision`（指定・指導の部署）、`ChildGuidanceCenter`。契約で選ぶ事業所（相談支援事業所など）は地区の担当（`SERVES`）が無いので、住所からは推定できない（名前から引く。計画 N-24）
  - 種類ごとの理由と、選ばなかった近い種類は `docs/journal/2026-11-05-g57-org-kinds.md`
- 担当の根拠（`servesBasis`：`Designated`／`PresumedByLocation`）と、区の一部だけを担当するか（`partOfArea`）を候補に添える。`PresumedByLocation` を `Designated` に格上げしない（tsunagu-net BRS-23）
- 点数づけをしない。区の担当を先に、市の担当を後に、名前の順に並べる
- Claude に渡すのは候補の `orgId` と名前だけ（公開情報）。区コード・住所・根拠は渡さない（`docs/external-api.md` NEXT-01）

### SEM-AREA-04 案と確定

- Claude は語りの文脈で候補から一つ選ぶか、選ばない（機関未確定）。候補の外の機関 ID は点検（`intake.check`）が止める
- 機関の名前が無い言及（住所からの推定）の関わりの確度はいつも `Inference`、終わり方は `Unknown`。案に確度を書かせない。AI 由来なので `Pending`。職員が承認して初めて確定する（N-21）。原文に機関の名前がある関わりの確度は SEM-REC-05（2026-11-11 河原さん）
- 後見（`Guardianship`）は推定で作らない。`GuardianshipCenter` を選んだ関わりは `Consultation` だけ（ほかの種類は点検が止める）
- 住所からの推定（`inferenceBasis` を持つ関わり）で作れる種類は `Consultation`（相談）と `Administrative`（手続き）だけ。ほかの種類（`AgencyContract`・`Guardianship`・`ServiceProvision` など）はゲートが止める。住所で分かるのは「この区の窓口が担当になりうる」ことだけで、契約や選任で決まる関わりは推し量れない（2026-11-05 河原さん。台帳 G-62）
- 親の介護の相談（親についての関わり）は、本人の関わりにしない。正典 v0.7 から、親を `Person` として持ち、その人に向けた関わり（`CONCERNS` → `Person`）にできる。ただし原文に「その人が相談した・その人に関わった」とはっきり書かれているときだけで、引用を付けて `Pending`。住所からの推定（候補から選んだ機関）では、本人以外の人の関わりを作らない（点検とゲートが止める。台帳 G-60）
- 窓口（`Window`）までは絞らない。機関の単位で止め、窓口は未確定にする。間違った窓口を確定させない

### SEM-AREA-05 本人の年齢で足す種類（2026-11-05 河原さん。台帳 G-57）

- 決まった規則で分ける。AI は使わない。出るのは候補で、決めるのは人の承認
- 年齢は、言及の時期（記録の `aboutDate`）で数える。時期が分からなければ今日で数える
- 65 歳以上：`ElderlyDivision`・`CommunityGeneralSupportCenter` を足す。区切りは介護保険の第 1 号被保険者（介護保険法（平成9年法律第123号）第 9 条第 1 号「六十五歳以上の者」。e-Gov で照合 2026-11-05）
- 18 歳未満：`ChildFamilyCenter` を足す。区切りは児童（児童福祉法（昭和22年法律第164号）第 4 条第 1 項「満十八歳に満たない者」。e-Gov で照合 2026-11-05）
- 年齢の数え方：誕生日の前日に満の年齢に達する。2 月 29 日生まれは、応当日の無い年は 3 月 1 日の前日に達する。根拠は年齢計算ニ関スル法律（明治35年法律第50号）第 1 項「年齢ハ出生ノ日ヨリ之ヲ起算ス」・第 2 項「民法第百四十三条ノ規定ハ年齢ノ計算ニ之ヲ準用ス」と、民法（明治29年法律第89号）第 143 条（どちらも e-Gov で照合 2026-11-05。年齢計算ニ関スル法律は条の番号を持たず、項だけ）。河原さんの jp-normalize の `age_at(..., legal=True)` と同じ答えになることを試験で固定した（4 月 1 日生まれは 3 月 31 日に 18 歳、2 月 29 日生まれは平年 2 月 28 日に加齢。`tests/test_org_estimate_age.py`）
- 生年月日の記録が無い（`birthDate` が無い、または `birthDatePrecision: Unknown`）：65 歳以上の窓口と 18 歳未満の窓口の両方を出し、「年齢の記録なし」と注記する
- 生年月日が年だけ（`Year`）・年月だけ（`Month`）で、区切りの前後どちらか決まらない：その区切りの窓口を出し、決まらない旨を注記する。精度（`birthDatePrecision`）が無ければ、日まで分かっているものとして読む
- 生年月日は推定の結果に入れない。Claude には渡さない（渡すのは候補の `orgId` と名前だけ）

## 任意後見と任意代理（2026-11-06 河原さん。台帳 G-62）

tsunagu-net の SEMANTICS v0.32 の BRS-49 と ENU-05・10・20 に合わせた。値と定義は正典 §4.5。条は tsunagu-net が e-Gov で照合した記録
（tsunagu-net `docs/laws/verified/laws-verified-voluntary-guardianship-2026-11-05.json`、2026-11-05 照合。現行の版 411AC0000000150_20260624_508AC0000000045 ほか）から引いた。

### SEM-GUARD-01 根拠の条

- 任意後見契約は、任意後見監督人が選任された時から効力を生ずる定めのある委任契約（任意後見契約に関する法律 第2条第1号）。公正証書でする（同 第3条）
- 効力の前の受任者は任意後見受任者、後は任意後見人（同 第2条第3号・第4号）。受任者の段階でも契約は登記され、受任者の氏名又は名称が記録される（後見登記等に関する法律 第5条第3号）
- 任意後見監督人の選任は、契約が登記され、本人の事理を弁識する能力が不十分な状況にあるとき、本人・配偶者・四親等内の親族・任意後見受任者の請求による（任意後見契約に関する法律 第4条第1項）
- 任意代理（`AgencyContract`）は委任（民法 第643条）と代理（民法 第99条第1項）による契約。「財産管理契約」の語は任意後見契約に関する法律に無い
- 任意後見契約の委任者は本人（任意後見契約に関する法律 第2条第2号）。親なき後の支援で、親が親自身のために結んだ任意後見は、親についての関わり（`CONCERNS` → `Person`。正典 §4.3、台帳 G-60）で、本人（`Client`）の後見の関わりではない

### SEM-GUARD-02 法改正（令和 8 年法律第 45 号）

- 民法等の一部を改正する法律（令和 8 年法律第 45 号。2026-06-24 公布）で、任意後見の効力が生じるのは任意後見開始の審判の時になり、監督の必要が明らかにないときは任意後見監督人を選任しないことができる。民法の後見・保佐は補助に一つになり、施行日前に始まった後見・保佐は施行の後も残る【未照合：改正後の条と附則。tsunagu-net が e-Gov の未施行の版を読んだが、照合の道具の外】
- 施行は公布の日から起算して二年六月を超えない範囲内において政令で定める日。政令は 2026-11-05 の時点で e-Gov に無い。施行日は政令で定まってから書く
- 施行の後、後見（`Guardianship`）・保佐（`Curatorship`）は新しく使わないが、値は消さない。ゲートで止めるのは政令の後（tsunagu-net の T-31a に合わせる）

### SEM-GUARD-03 任意後見（効力前）を案にするとき（2026-12-30 河原さん。台帳 G-129・G-130）

- 案にできる後見の関わりは、任意後見の効力前（`VoluntaryGuardianshipContracted`）だけ。原文に、任意後見の契約をしたことと、まだ効力が無いことが、はっきり書かれているときに限る
- 止めるもの（案にせず、事実の記録としてだけ残す）：効力の有無が読めないもの。効力が生じていると読めるもの。法定後見（後見・保佐・補助）。契約が今は無いもの（解除・取消し・撤回・無効・終了・断った、など）。本人以外の契約と読めるもの（誰の契約かを職員に聞くよう理由に出す）。原文のほかの所に、効力の発生・監督人の選任・契約の解除などがあるもの（引用だけでなく原文全体を見る）。根拠が推測の記録だけのもの。「予定」「と思う」「らしい」「分からない」などが付くもの
- 効力前の根拠にする語：「まだ効力はない」「効力は生じていない」「発効していない」「監督人はまだ選任されていない」「効力前」など。「監督人がいない」「付いていない」は根拠にしない
- 受任者は推し量らない。引用に機関の名前があれば、候補から職員が選ぶ。無ければ、機関に結ばない（SEM-REC-05）。受任者が人のときに、その人に結ぶ形はまだ無い
- 通った案にも、「誰の契約か、解除されていないか、効力が生じていないかを原文で確かめる」という注意を出す
- ゲートの検証は、類型（`guardianshipType`）の無い後見の関わりを止める
- 語の決まりでは、すべての言い回しは拾えない。迷う文は止める側に倒す
- 法改正（SEM-GUARD-02）の施行の後は、効力が生じるのが任意後見開始の審判の時に変わる。上の「監督人はまだ選任されていない」を根拠にする決まりは、施行日が決まった時に直す

## 記録の書き方と読み取り（2026-11-06 河原さん。台帳 G-42・G-52）

### SEM-REC-01 語りの中の人は役割の名前で書く

- 語りや記録を登録するとき、本人以外の人は実名ではなく役割の名前で書く（例：母・主治医・担当の相談員）。記録の原文（`text`）と引用（`quote`）は自由な文なので、読み取りの包みの伏せ字（項目の名前と、実名とそっくり同じ文字列）では拾いきれないため
- 読み取りの包みは、記録の原文全体（`text`）を返さない。引用（`quote`）は求められたとき（道具 `read_quote`）だけ、200 字までを返す。自由な Cypher では `text`・`quote` を読ませない（台帳 G-42 (1)）

### SEM-REC-02 仮名で呼ぶ

- 職員は Claude の中では本人を仮名（`displayCode`）で呼ぶ。名前から仮名を引く入口は Claude の外（手元の小さなコマンドか画面）に置き、MCP の包みには名前を受け取る道具を作らない。包みが名前を受け取ると、名前と仮名の対応が Anthropic の側の記録に残るため（台帳 G-42 (2)）。使いにくければ、実データを入れる前にもう一度決める

### SEM-REC-03 禁忌には根拠の記録が要る

- 新しい禁忌（`NgAction`）には、根拠の記録（`EVIDENCED_BY` → `Record`）が一つは要る。無ければゲートが止める（ADR D5。台帳 G-52 (7)）
- 職員が直接知った禁忌は、先に職員の記録（`Record`、`kind: Observation`）を作り、それを根拠にする
- 取り込みの案の禁忌・推奨ケアの候補は、同じ案の事実を根拠に指す。指していない候補はゲートが止める。新しい推奨ケア（`CarePreference`）にも、由来によらず根拠の記録が要る。職員が直接知ったことは、禁忌と同じく先に職員の記録（`kind: Observation`）を作る（台帳 G-63。正典 v0.9 §6）

### SEM-REC-04 面接記録・見立て・新しい人の根拠（2026-11-10 河原さん。確認点 L-0。台帳 G-95。正典 v0.13。接触の一文の記録の種類は 2026-11-12・台帳 G-99。見立ての記録の種類は 2026-11-12・台帳 G-100、近隣・知人は台帳 G-101）

面接記録の書き方
- 相談支援の面接 1 回（訪問・来所・電話・同行・会議・文書のやり取り）を `SupportLog` 1 件にする。面接の中で聞いた事実・見たことは、事実ごとに `Record` に分ける（`kind: Interview`／職員が見たことは `Observation`）。禁忌・推奨ケア・食い違いの根拠になれるのは `Record` だけ
- 接触そのものを述べる一文（「自宅を訪問。母と本人に会う。」「電話で聞き取った」など、記録者がしたこと・見たこと）は `kind: Observation`。相手が語った中身（「〜とのこと」「〜と話した」）は `kind: Interview`。「聞き取った」と書いてあっても、聞いたという行為を述べるだけの一文は `Observation`
- `SupportLog` の項目の埋め方：`date`＝接触の日、`contactKind`＝接触の種類（合わなければ空）、`situation`＝どこで・誰と（同席者は役割の名前で。例「自宅。母と本人」。GH では今までどおり食事・作業などの場面）、`action`＝記録者がしたこと、`nextAction`＝次の調整（記録者の予定。`Record` にしない）、`note`＝ほか
- `effectiveness` は行動支援の記録だけが使う。効果の判定は職員が行い、Claude の案には書かせない
- 同席者を人のノードと結ぶ関係は作らない（`situation` に役割の名前で書く）。話し手は事実ごとの `TOLD_BY`
- `SupportLog` の根拠（`EVIDENCED_BY`）は、案の事実の引用一つ（接触の一文）に結ぶ

印の無い原文（2026-12-30 河原さん。台帳 G-127 (2)）
- 家族が書いた文書など、確度の印の無い原文から作る記録は、確度を `Unspecified`（確度の記載なし）のままにする。`Hearsay` や `Inference` に寄せない
- 表示では、確度と情報源を並べて出す（例：確度の記載なし／家族・親族。区切りは「／」。2027-01-01 河原さん。台帳 G-164）。確度が無いことを、情報源で補って読めるようにする

見立て（記録者自身の受け取り方・推測）の書き方
- 見立ては、原文で【推測】の印を付けた一文を `Record` にする。`certainty: Inference`（約束 3 の「記録者の推測」）。`informantKind` に値は足さない
- `informantKind` は、その見立てのもとになった話・観察の情報源を書く：本人の話から `Self`、家族の話から `Family`、職員が自分で見たことから `Agency`、既存の記録だけから `DocumentOnly`。記録者は `AUTHORED_BY` の `Staff`。`TOLD_BY` は張らない（誰かが言ったことではない）
- 見立ての記録の種類（`kind`）は、もとになった情報に合わせる：本人・家族・近隣や知人の話から（`informantKind` が `Self`・`Family`・`Neighbor`）なら `Interview`、記録者の観察から（`Agency`）なら `Observation`、既存の記録だけから（`DocumentOnly`）なら `Document`。見立てであることは確度 `Inference` が表し、記録の種類に見立ての意味を持たせない
- 記録の出どころは、次の順で決めて表示する（2026-12-31 河原さん。台帳 G-160・G-163。窓・端末・スキル・出力で同じ言葉）。`PROVIDED_BY` の無い `Agency` を、一律に「記録者の観察」とは読まない（電話で他の機関の人から聞いた話を、記録者の観察と取り違えないため）：
  1. 提供元の線（`PROVIDED_BY`）がある → 「他の機関の書面」（提供元の機関の名前を添える）
  2. 情報源が機関（`Agency`）で、提供元の線が無く、話した人の線（`TOLD_BY`）がある → 「他の機関の人から聞いた話」
  3. 情報源が機関で、提供元の線も話した人の線も無く、記録の種類が観察（`Observation`） → 「記録者の観察」
  4. 情報源が機関で、上のどれでもない → 「機関の情報（出どころの記録なし）」（直す方法は作らず、表示だけ）
  - 情報源が機関でなく、提供元の線も無い記録（本人・家族の話など）には、出どころを足さない
- 確度と情報源は、必ず並べて、日本語の表示名で出す（例：「伝聞／家族・親族」）。確度だけを出さない
- 見立ては禁忌・推奨ケアの候補の根拠になれる。候補は根拠の確度（`Inference`）を引き継ぐ。根拠が見立てだけの候補は、禁忌（`NgAction`）は入口の点検で止め（推測だけで禁忌にしない）、推奨ケア（`CarePreference`）は注意を出して通す

新しい人の根拠
- AI が案に出す新しい人（`Person`）は、同じ案の中で、その人が話した記録（`TOLD_BY`）か、その人についての関わり（`CONCERNS`）か、本人との関係（`RELATED_TO`）のどれかで結ぶ。どれにも結ばれない新しい人は、入口の点検でも受付の検証でも止める

職員の補足メモ（2026-12-30 河原さん。台帳 G-127 (3)・G-124 (3)。範囲は 2026-12-31・台帳 G-134・G-160）
- **自分の記録（`OwnCaseRecord`）に限る。** 原文に無い日付や指定を、職員が後から答えたときは、職員の言葉のままの「補足メモ」（記録者と日付つき）を原文に足し、そこから引用する。Claude は言い換えない・代わりに書かない・印を足さない
- 他の機関の書面（`ProvisionDocument`）には、メモを原文に足さない・引用にも使わない（台帳 G-134）。書面の提供元の別の呼び名は、受付の窓に打つ（SEM-REC-07）
- 職員の判断で決めた日は、メモにそう書く
- キーパーソンの指定も、この方法で行う（形は正典 v0.16 で決める。今は受付が受けない）。専用の道具は作らない
- 年月までしか分からない日付は、案に書かない。受付（入口の点検）が止め、日を職員に聞くよう理由に出す

日付の読み方（台帳 G-127 (4)・G-128）
- 日付は、年月日が引用にひと続きで書かれているときだけ読む。和暦（令和・平成・昭和。元年を含む）は受付が西暦に換算して確かめ、換算したことを注意に出す。略記（R9.3.31 など）は読まない
- 例外は一つ：年のある「○年○月末まで」「○年○月末日」だけは、月の末日と読む。換算は受付が行い（Claude は末日を書かない）、換算したことを注意と、関わりの `note` に残す
- 「ごろ」が付くもの、年の無いもの、月だけのものは換算しない

### SEM-REC-05 原文に書かれた関わりの確度と終わり方（2026-11-11 河原さん。台帳 G-97。終わり方は 2026-11-12・台帳 G-98。名前の無い場合は 2026-12-30・台帳 G-129）

- 原文に機関の名前（呼び名を含む）があり、案の関わりに `orgName` として写した関わりは、誰も推測していない。その関わりの確度は、根拠の記録（同じ引用の事実の `Record`）の確度を写す。それより強くしない。終わり方は `Unknown`、AI 由来なので `Pending` で、職員が承認して初めて確定する（SEM-AREA-04 と同じ）
- 職員が候補から選んで機関に結んだか、候補が無くて機関未確定のままかで分けない。確度は案を入れた時に決まり、作った後は変えない（正典 §4.2）。機関が決まっていないことは、機関に結ばれていない（`HAS_INVOLVEMENT` が無い）ことで示す
- 印の無い原文の記録は `Unspecified`（確度の記載なし）なので、関わりも `Unspecified` のまま写す。`Inference` に寄せない
- 推定の根拠（`inferenceBasis`）は持たない（住所からの推定ではないため）
- 一つの関わりに `orgName` と、住所からの推定の候補から選んだ `orgId` の両方があれば、入口の点検が止める（確度の決まりが違うため）
- 終わり方（`howEnded`）：名前のある関わりは、案に `Ongoing` だけを書ける（任意）。原文から今も続いていると読めるときだけ書く。読めなければ書かず、`Unknown` で入る
- 終わった値（`Lapsed`・`DeclinedByPerson`・`EndedByAgency`）が案にあれば、入口の点検が止める。止めた理由に「終わった関わりは今は案に書けない。事実の記録としては入る」と出す
- 名前の無い関わりのうち、住所からの推定で作るものは、今までどおり終わり方はいつも `Unknown`。案に `howEnded` があれば止める
- 名前の無い関わりのうち、原文に書かれた契約から作るもの（今は、任意後見の効力前で、受任者が原文に書かれていないものだけ。SEM-GUARD-03）は、推定ではない。確度は根拠の記録の確度を写し、それより強くしない。推定の根拠（`inferenceBasis`）は持たない。機関には結ばない（受任者は推し量らない）

### SEM-REC-06 新しい人と本人との続柄（2026-11-12 河原さん。台帳 G-102）

- AI が案に出す新しい人（`Person`）に、本人との続柄（`RELATED_TO.kind`）を書けるのは、原文に続柄が書いてあるときだけ（「母」「姉」「主治医」「近所の人」）。推し量って書かない
- 案に書ける値は、親族の 8 つ（`Parent`・`Child`・`Spouse`・`Partner`・`Sibling`・`Grandparent`・`Grandchild`・`OtherRelative`）と `PrimaryDoctor`・`Neighbor`。`KeyPerson`・`Helper`・`OtherSupporter` は判断や役割の評価を含むので案に書けず、入口の点検が止める。`KeyPerson` は職員が決める
- 根拠は、その続柄が読める引用の記録（同じ案の事実の `Record`）。確度は根拠の記録の確度を写し、それより強くしない
- 新しい人を作る前に、照会口で既にいる人の続柄を読む。同じ続柄の人がいれば、同じ人として結ぶかを職員に尋ねる。続柄が同じでも同じ人とは決めない（D8）
- 既にいる人に、後から続柄を足す道は今は無い
- 続柄の語の一覧（下の表）に語を足すのは、台帳に記録すれば足りる。値を足す・値の意味を変えるのは河原さんの承認による

続柄の語の一覧（入口の点検が読む。長い語を先に当て、別の続柄の語を含む語（「祖母」の「母」など）は長いほうで読む）

| 値 | 語 |
|---|---|
| `Parent` | 母・父・お母さん・お父さん・お母様・お父様・母親・父親・ママ・パパ・おかあさん・おとうさん・実母・実父・養母・養父 |
| `Child` | 息子・娘・長男・長女・次男・次女・三男・三女・子ども・子供・お子さん・お子様 |
| `Spouse` | 妻・夫・配偶者・奥さん・奥様・旦那・ご主人・主人 |
| `Partner` | 内縁の妻・内縁の夫・内縁・事実婚・パートナー |
| `Sibling` | 姉・兄・妹・弟・きょうだい・兄弟・姉妹・お姉さん・お兄さん・姉さん・兄さん・実姉・実兄・実妹・実弟 |
| `Grandparent` | 祖母・祖父・祖父母・おばあさん・おじいさん・おばあちゃん・おじいちゃん・おばあ様・おじい様 |
| `Grandchild` | 孫・お孫さん |
| `OtherRelative` | 叔母・伯母・叔父・伯父・おば・おじ・おばさん・おじさん・義母・義父・義姉・義兄・義妹・義弟・義理の母・義理の父・義理の姉・義理の兄・義理の妹・義理の弟・継母・継父・姪・甥・いとこ・従兄弟・従姉妹・親戚・親族・曾祖母・曽祖母・曾祖父・曽祖父・兄嫁・弟嫁 |
| `PrimaryDoctor` | 主治医・かかりつけ医・かかりつけの医師 |
| `Neighbor` | 近所の人・近所・近隣・隣人・お隣・隣の人・知人 |
| （続柄にしない語） | 母方・父方・大丈夫・工夫 |

### SEM-REC-07 書面の提供元の名前・呼び名と、書面の情報源（2026-12-31 河原さん。台帳 G-155・G-156。正典 v0.15）

- 他の機関の書面（`ProvisionDocument`）から入る記録は、`PROVIDED_BY` で提供元の機関に結ぶ。どの機関かは、職員が受付の窓で選ぶ
- `PROVIDED_BY.nameInDocument` は、書面に書かれた提供元の名前。受付が、原文にあることを確かめた文字（案の `providerName`）と一字も違わない。書面から入る記録の線には、いつも入る
- `PROVIDED_BY.searchedName` は、原文の名前では候補を示せず、職員が受付の窓に打った呼び名で候補を引いたときの、その呼び名。窓で打たれて点検を通った文字（前後の空白を除いたもの）。原文の名前で候補が出たときは持たない。打つのは機関の名前だけで、人の名前や事情は書かない（窓にそう出す）
- 二つとも、書くのは受付だけ（案に書く欄は無い）。作った後に変えない。提供元が違っていたら、記録を差し戻して出し直す
- **二つとも、照会口では返さない。** `searchedName` は職員が自由に打った文、`nameInDocument` は機関の名前そのもの（個人の側は、機関を機関 ID だけで持つ）。照会の文に項目の名前があれば、流す前に止める。線や道筋をまるごと返したときも外す。値が同じ文字列を伏せる方法は使わない（機関の名前まで伏せるため）。見るのは、未確定の一覧・`show`・承認の出力（端末の道具 `review_proposals.py`）
- 表示は、原文の名前・職員が打った呼び名（あるときだけ）・職員が選んだ機関（名前・所在地・見分ける情報）を、この順に並べる。項目の無い線（v0.15 より前に入ったもの）は「原文の名前の記録なし」と出し、止めない。さかのぼって埋めない
- **書面の事実の情報源（`informantKind`）は `DocumentOnly`。** 職員は書面を読んだだけで、機関の人から聞いていない。提供元の機関は `PROVIDED_BY` が表し、情報源では表さない。受付（入口の点検）は、書面の事実にほかの値が書かれていれば止める。v0.15 より前に `Agency` で入った書面の記録は、そのまま残す（未確定のものも、今のまま承認・差し戻しができる）
- 情報源の値で、事実の強さの順を付けない。書面の事実の確かさは、二段の確度（受けた側の `certainty` と、提供元の `providerCertainty`）で読む
- 他の機関から口頭で聞いた記録（電話など）は、この決まりの外（自分の記録で `Agency`。`PROVIDED_BY` は無い。SEM-REC-04）

### SEM-EXP-01 失効の読み方と、失効の案（2027-01-01 河原さん。台帳 G-167。正典 v0.16）

- 失効は「前は事実だったが、今は当てはまらない」こと。禁忌・推奨ケアの終わりの日（`validTo`）で表す。そもそも事実でなかったもの（取り違え・読み違い）は失効にせず、取り消し（正典 v0.17。SEM-WDR-01）で扱う
- **読み方：`validTo` が空なら有効。`validTo` の日は当日まで有効（その日を含む）。翌日から失効。** 「今日」は日本の日付（照会では `date({timezone: 'Asia/Tokyo'})`。DB の時計は日本時間とは限らない）。照会の書き方は「`validTo` が空でなく、`validTo < today`」の一つにそろえる
- 失効しても、状態（`status`）は有効（`Active`）のまま。無効（`Inactive`）は、差し戻し・取り消しのためのもので、失効と取り違えない
- 失効したものを、黙って落とさない。緊急時は、有効な禁忌の後に、失効したものを短く（事実の文と終わりの日だけ）出す。有効なものが 0 件で失効だけがあるとき、確認の記録があっても「確認済み（0 件）」とだけ言わず、「有効 0 件・失効 n 件」と言う
- 終わりの日を書く道は、失効の案（`ChangeProposal`。種類 `Expire`）だけ。Claude が案を出し、未確定で入り、職員が承認したときに、対象の `validTo` が同じトランザクション（ひとまとまりの書き込み。途中で止まれば全部が無かったことになる）で書かれる。承認の記録（`AuditLog`）は、失効の案の `Approve` 一件
- 根拠は、同じ案の新しい自分の記録か、既にある有効な記録。既にある記録を根拠にするとき、案の引用は、その記録に残っている引用（`Record.quote`）の中にある文字と一字も違わないこと（全文の一致ではない）
- 終わりの日の出どころ：根拠の引用に「日」まで書かれた日付（和暦と月末の換算は受付の決まりと同じ）か、根拠の記録の聞いた日（`heardOn`）・出来事の日（`aboutDate`）と一致するときだけ受ける。どれにも合わなければ止め、職員の補足メモを原文にした新しい記録を根拠に出し直す。Claude は終わりの日を自分で決めない
- 根拠の記録が見立て（`Inference`）だけの失効の案は、禁忌では止め、推奨ケアでは注意を出して通す（禁忌・推奨ケアを作るときと同じ。SEM-REC-04）
- 同じ対象に未確定の失効の案があるときは、二つ目を止め、先にある案の ID（CHP-…）を返す。今の終わりの日と同じ日の案、有効の始まり（`validFrom`）より前の日の案も止める
- 一度書いた終わりの日を別の日に変えるのも、新しい失効の案で行う。終わりの日を外す（空に戻す）道は、今は無い。誤って承認した失効を戻すのは、取り消し（v0.17。SEM-WDR-01）で、承認済みの失効の案を取り消す
- **数え方をそろえた（2027-01-02 河原さん。台帳 G-176。正典 v0.18。SEM-HND-01）：** 続柄の `until`・関わりの `endDate`・役割の担い手（`PERFORMS`）の `until`・年金と手当の `endDate` も、禁忌・推奨ケアの `validTo`（当日まで有効）と同じに、「その日までは続き、翌日から終了」と読む。v0.17 までは、続柄と関わりは「今日以前なら終了」（その日は、もう終了）で、一日ずれていた。交代の計画（正典 v0.18）でそろえた。住まいの `until` は変えない（住み終わりの日）。終えた続柄は `Inactive` にしない（下の SEM-HND-01）

### SEM-WDR-01 取り消しの読み方と、取り消しの案（2027-01-01 河原さん。台帳 G-162・G-169・G-170。正典 v0.17）

- 取り消しは「そもそも事実でなかったもの」に使う（取り違え・別人の書面・読み違い）。前は事実で、今は当てはまらなくなったものは、失効（SEM-EXP-01）で扱う
- 取り消せるもの：有効な禁忌・推奨ケア・記録と、承認済みの失効の案。未確定のものは差し戻しで扱う。事実を一つだけ取り消せるのは、禁忌と推奨ケアだけ。ほかの事実は、根拠の記録を取り消す
- 道は、取り消しの案（`ChangeProposal`。種類 `Withdraw`）だけ。Claude が案を出し（一回に一件。ほかのものと一緒に出さない。原文は要らない）、未確定で入り、職員が窓で確かめて承認する。根拠の記録は求めない
- **理由**は、職員が承認のときに窓に打つ（4〜200 字、一行。人の名前を書かない）。取り消しの案の `Approve` の記録（`AuditLog.reason`）一件にだけ残る。Claude には返らず、照会口でも読めない。読めるのは端末（`scripts/review_proposals.py list --withdrawn`）だけ
- 承認すると、対象の状態が無効（`Inactive`）になる。**記録を取り消したときに一緒に外れるもの**：その記録だけを有効な根拠にする有効な事実、その記録だけを根拠にする有効な続柄（人は無効にせず、続柄だけ外す）、その記録だけを確かめた有効な確認の記録（`Review`。`CONFIRMS` の線で記録に結ばれる。根拠の線ではない）、その記録が無いと出せない承認済みの失効の案。ほかに有効な根拠がある事実は残る。未確定のものは状態を変えず、ID を返す（後で差し戻す）
- 承認済みの失効の案が残るのは、残る有効な根拠だけで同じ案を出せるときに限る（禁忌は見立てだけでない。終わりの日が、残る根拠の引用の日付か、聞いた日・出来事の日と合う）。合わなければ一緒に取り消す
- 承認済みの失効の案が外れたとき、対象の終わりの日（`validTo`）は、残っている承認済みの失効の案のうち、承認がいちばん新しいものの日付に決め直す。無ければ空（有効に戻る）。対象ごと取り消されるときは決め直さない。対象が有効でない失効の案は、取り消せない（状態は変えずに残る）
- **同じ書面から入った、ほかの記録**は、一緒には取り消さない（記録は引用ごとに一件）。窓の「残すもの」に件数を出し、返事に残りの ID を有効と未確定に分けて返す。別人の書面なら、残りも一件ずつ取り消す（未確定は差し戻す）
- 外したもの一つずつに、`Inactivate` の記録（`AuditLog`）が残る。**読むときは、取り消したものの中身を出さず、「取り消した禁忌が n 件」と数だけ出す**（`Inactivate` の記録で数える。差し戻しは `Reject` なので混ざらない）。緊急時は、有効なものが 0 件の領域でだけ数の行を出す
- 取り消した・差し戻した記録は、根拠の一覧にも、食い違いの数にも入れない。取り消した記録の引用は、照会口（`read_quote`）では返さず、状態だけを返す
- **0 件の言い方**：取り消しがあった領域で有効なものが 0 件のとき、確認の記録があっても、取り消しより後の確認（`Review.reviewedAt` が、その領域の最後の `Inactivate` の時刻より後）でなければ「確認済み（0 件）」と言わず、「未確認（取り消した禁忌が n 件）」と言う。同じ時刻や前の確認は数えない。取り消した禁忌が 0 件でも、確認の記録が取り消されて残っていなければ「未確認」
- 取り消しを戻す道具は無い。間違えて取り消したものは、案を出し直して承認する（出し直すまで、緊急時にも出ない。出し直すと未確定として出て、承認で有効に戻る）。禁忌・推奨ケアだけを取り消したときは、根拠の記録が有効なので、その記録の ID を根拠に事実だけを足す（SEM-ADD-01）。記録ごと取り消したときは、原文から出し直す。取り消したものの中身は、端末の `show` で読める。戻す道具を作らないことは、架空の 3 事例を通した後に見直す

### SEM-HND-01 終わりの日の数え方と、交代（2027-01-02 河原さん。台帳 G-175・G-176。正典 v0.18）

- **終わりの日の数え方は一つ。** 続柄の `until`、関わりの `endDate`、役割の担い手の `until`、年金と手当の `endDate`、禁忌・推奨ケアの `validTo` は、どれも「その日までは続き（有効）、翌日から終了（失効）」。「今日」は日本の日付（`Asia/Tokyo`）。住まいの `until` だけは別（住み終わりの日）
- **終えた続柄の状態は変えない。** 有効（`Active`）のまま、終わりの日（`until`）だけを書く。読むときは、終わりの日で終了を決める。先の日付の交代（「4 月 1 日から姉に替わる」）を書いても、その日が来るまでは前の人が緊急時に出る。状態が `Inactive` の続柄は、差し戻したか、取り消したもの（そもそも事実でなかった）
- **状態だけで数えない。** 「今のキーパーソン」「今の後見」を数えるときは、状態と終わりの日の両方を見る（スキルの照会、取り消しの窓の「残り」の数）
- **順位の重なりは、期間が重なるかで見る。** 先の日付の交代では、前の人（終わりの日まで）と次の人（翌日から）が、どちらも有効で同じ順位になる。期間が重ならなければ、重なりに数えない
- **確認の後に終わった人がいて、今 0 人のとき。** キーパーソンの確認の記録（`Review`）が前にあっても、その確認より後（同じ日を含む）に終わった人がいて、今のキーパーソンが 0 人なら、「確認済み（0 件）」と言わず「未確認（終わった人が n 人）」と出す。最後の終わりの日より後の日に確認があれば、「確認済み（0 件）」と言える
- 監査の記録の `Inactivate` は、取り消しだけが使う。交代で終えた続柄には書かない（「取り消した○が n 件」に、交代で終えた人を数えないため）。交代の承認で残すのは、変更の案の `Approve` 一件
- **交代の案（`Handover`）は、まだ受け付けない。** 正典に値と中身（`kind`・`rank`・`until`・`successorPersonId`）を決めた。当てる処理（キーパーソンを案に書ける場合、既にいる人を窓で選ぶ、一つの窓で承認する、記録を取り消したときに前の人を戻す）は、次の段で作り、そのときにこの節に決まりを足す。それまで、受付とゲートは交代の案を止める。キーパーソンを案に書けないこと（SEM-REC-06）も、それまで変わらない

### SEM-ADD-01 承認済みの記録を根拠に、事実だけを足す（2027-01-01 河原さん。台帳 G-144・G-145・G-172・G-173。正典の版は上げない）

- 有効な記録を根拠に、書き漏らした事実を後から足せる。足せるのは、禁忌・推奨ケア・手帳と受給者証・診断・本人の希望・親の役割・年金と手当・生活歴。続柄・関わり・面接記録は足せない（続柄は交代の段階で扱う。関わりは、原文のほかの所を確かめる決まりがあるので、原文の無い形では足さない）
- 案の形：事実を書く欄の一件ずつに `evidenceRecordId`（その記録の ID）。自分の記録（`OwnCaseRecord`）の案にだけ書ける。他の機関の書面の記録を根拠にするときも同じ形で出す。一つの案に、新しい記録からの事実と一緒に書ける。取り消しの案とは一緒に出せない
- 根拠にできるのは、その本人の有効な記録だけ。引用は、記録に残っている引用（`Record.quote`）の中にある文字と一字も違わないこと（空白や句読点も変えない）。原文は出し直させない。指した部分は、点検に使うだけで残さない（承認の窓には、記録の引用の全部が出る）
- 足した事実は未確定で入り、職員が一件ずつ承認する。確度は持たせない（根拠の記録から読む）。新しい記録は作らない。提供元の線（`PROVIDED_BY`）には触れない
- 点検は、新しい記録からの事実と同じ。数字は、記録の引用の全体ではなく、指した部分と比べる（指した部分に無い数字を足さない）。日付は、指した部分に「日」まで書かれ、記録の引用でも一行の中にあること。根拠が見立て（推測）の記録だけなら、禁忌は止め、ほかは注意で通す
- **二重の登録**（同じ記録を根拠に、同じ種類で、事実の文が空白と改行を除いて同じ）：既にあるものが未確定・有効・失効なら止め、その ID を返す。取り消した・差し戻したものなら通し、注意と、承認の窓の行（前の日付と理由）で知らせる
  - **禁忌の文が同じで危険度だけが違うとき**は、止めずに注意で通す（既にあるものが未確定・有効のとき）。窓に「同じ記録を根拠に、危険度の違う同じ禁忌が有効（または未確定）：今の危険度」と出す。古いほうは、新しいほうを承認した後に取り消す（先に取り消すと、その間、緊急時に出ない）。古いほうが未確定なら、差し戻す（未確定のものは、取り消しの案が止まる）
    - **新しいほうが軽いとき**（台帳 G-174）：窓に「危険度が下がる：生命に関わる → 不快・ストレス」と「今の危険度（生命に関わる：その禁忌の ID）が正しければ、この案を差し戻す」を出す。重いほうを取り消すとは案内しない。承認の後も、重いほうを残すか取り消すかは職員が決める（Claude から取り消しを勧めない）。重さの順は、生命に関わる ＞ パニックを招く ＞ 不快・ストレス。古いものが二件以上あるとき（軽いものと重いものの両方が有効な所へ、中間を出すなど）は、窓の「差し戻す」「取り消す」の行を古いものごとに一行にし、対象の ID と危険度を書く（2027-01-02 河原さん。台帳 G-176）
  - **一つの案の中の二重**（同じ記録を根拠に、同じ種類で、事実の文が同じものが二つ。台帳 G-174）：項目がすべて同じもの、種類が同じで項目だけが違うもの、危険度だけが違う二つの禁忌は止める（どちらが正しいかを決めてから出す）。種類が「その他」で項目が違うものは注意で通す
  - 手帳・年金と手当・診断・親の役割などで、種類（名前）が同じで、ほかの項目（等級・日付・頻度など）だけが違うときは止める。項目の書き漏らし・誤りを直す道は、今は「根拠の記録を取り消し、原文から出し直す」。種類が「その他」（`Other`）の手帳・手当は、別のもののことがあるので、項目が違えば注意で通す
  - 別の記録を根拠に、同じ内容の事実が未確定・有効であるときは、止めずに注意で知らせる（根拠を足すのは、人の指定）
- 止める・注意の文に、事実の文・引用・理由を入れない（ID と日付だけ）。理由は、窓と端末にだけ出す
- 見る所：形・数字・日付は入口の点検、記録との照らし合わせは受付、記録が有効でこの本人のものか・推測だけの禁忌・二重の登録はゲート（AI 由来の事実が、既にある記録を根拠にするとき）
- **新しい記録は、本人に結ぶ**（`ABOUT`。台帳 G-174）：本人に結ばれていない記録は、ゲートが止める（取り消しも廃棄も、本人を手がかりにするので届かない）
- 有効でなくなった根拠の記録は、取り消したものは「取り消し済み」、差し戻したものは「差し戻し済み」と出す（窓・端末・承認できない理由）。見分けられないときは「差し戻し済みか、取り消し済み」
- **人の指定で根拠を後から足す**（`link_evidence`）も同じ前提：結べるのは、有効な記録を、同じ本人の、有効か未確定の事実に。取り消した・差し戻した記録や事実、ほかの本人の記録、どの本人にも結ばれていない事実には結ばない。関わりが本人以外（親など）に向いているときは、その人が続柄で結ばれている本人で照らす（取り消した・差し戻した続柄は数えない）
- 足した事実も、根拠の記録を取り消せば一緒に外れる（SEM-WDR-01）。禁忌・推奨ケアだけを間違えて取り消したときは、根拠の記録が有効なので、この形で出し直す

## 項目の表示名（2026-11-11 河原さん。段階 L の確かめ）

承認の前に職員が見る画面（`scripts/review_proposals.py show`）に出す項目の日本語の表示名。コード（`nest/semantics.py` の `field_names`）はこの表から読む。
正典の項目・必須・列挙値は変えない（名前を添えるだけ）。伏せる項目（実名・かな・電話・住所・生年月日）、ID、引用（`quote`）、指紋（`sourceHash`・`documentHash`）は画面に出さないので、表に載せない。

### SEM-FIELD-01 表示名

| ラベル | 項目 | 表示名 |
|---|---|---|
| `SupportLog` | `date` | 面接・支援の日 |
| `SupportLog` | `contactKind` | 接触の種類 |
| `SupportLog` | `situation` | 状況 |
| `SupportLog` | `action` | 対応 |
| `SupportLog` | `effectiveness` | 効果 |
| `SupportLog` | `nextAction` | 次の対応 |
| `SupportLog` | `note` | 注記 |
| `NgAction` | `action` | してはいけないこと |
| `NgAction` | `riskLevel` | 危険度 |
| `NgAction` | `reason` | 理由 |
| `NgAction` | `validFrom` | 有効の始まり |
| `NgAction` | `validTo` | 有効の終わり |
| `CarePreference` | `category` | 種類 |
| `CarePreference` | `instruction` | 支え方 |
| `CarePreference` | `priority` | 優先度 |
| `CarePreference` | `validFrom` | 有効の始まり |
| `CarePreference` | `validTo` | 有効の終わり |
| `Record` | `kind` | 記録の種類 |
| `Record` | `text` | 要約 |
| `Record` | `certainty` | 確度 |
| `Record` | `informantKind` | 情報源 |
| `Record` | `aboutDate` | 出来事の日 |
| `Record` | `heardOn` | 聞いた日 |
| `Record` | `providerCertainty` | 提供元の確度 |
| `Record` | `receivedOn` | 書面を受けた日 |
| `Person` | `note` | 注記 |
| `Involvement` | `kind` | 関わりの種類 |
| `Involvement` | `howEnded` | 終わり方 |
| `Involvement` | `certainty` | 確度 |
| `Involvement` | `startDate` | 始まり |
| `Involvement` | `endDate` | 終わり |
| `Involvement` | `guardianshipType` | 後見の類型 |
| `Involvement` | `serviceTypeName` | サービスの種類 |
| `Involvement` | `inferenceBasis` | 推定の根拠 |
| `Involvement` | `note` | 注記 |
| `Condition` | `name` | 特性・診断の名前 |
| `Condition` | `diagnosisDate` | 診断の日 |
| `Wish` | `content` | 願い |
| `LifeHistory` | `era` | 時期 |
| `LifeHistory` | `episode` | 出来事 |
| `CareRole` | `name` | 役割 |
| `CareRole` | `frequency` | 頻度 |
| `CareRole` | `priority` | 優先度 |
| `CareRole` | `note` | 注記 |
| `Certificate` | `type` | 種類 |
| `Certificate` | `grade` | 等級 |
| `Certificate` | `issuedDate` | 交付の日 |
| `Certificate` | `nextRenewalDate` | 次の更新の日 |
| `PublicAssistance` | `type` | 種類 |
| `PublicAssistance` | `startDate` | 始まり |
| `PublicAssistance` | `endDate` | 終わり |
| `Residence` | `certainty` | 確度 |
| `Residence` | `areaCode` | 団体コード（区） |
| `Residence` | `since` | 住み始め |
| `Residence` | `until` | 住み終わり |
| `Review` | `domain` | 確かめた領域 |
| `Review` | `reviewedAt` | 確かめた日時 |
| `Review` | `informantKind` | 情報源 |
| `Review` | `note` | 注記 |
| `RetentionDecision` | `decidedOn` | 判断の日 |
| `RetentionDecision` | `decision` | 判断 |
| `RetentionDecision` | `reason` | 理由 |
| `RetentionDecision` | `nextReviewOn` | 次の見直しの日 |
| `ChangeProposal` | `kind` | 変更の種類 |
| `ChangeProposal` | `targetLabel` | 対象の種類 |
| `ChangeProposal` | `targetId` | 対象の ID |
| `ChangeProposal` | `payload` | 変える項目と値 |
| `Client` | `displayCode` | 仮名 |
| `Client` | `birthDatePrecision` | 生年月日の精度 |
| `Client` | `bloodType` | 血液型 |

## 列挙値の表示名（計画 N-27。台帳 G-47）

正典 §4.5 の列挙値の日本語の表示名。コード（`nest/semantics.py`）はこの表から読む。コードに日本語名の対応表を直に書かない。
tsunagu-net と同じ列挙（`status`・`origin`・`certainty`・`informantKind`・`recordKind`・`howEnded`・`guardianshipType`・`staffRole`、`involvementKind` の 9 つ、`clientRelationKind` の親族の 8 つ）は、tsunagu-net の SEMANTICS §3（ENU-01〜ENU-20）の日本語に合わせた。ほかは nest-support で付けた（2026-11-06。止まる点 E-1 で見ていただく）。
`certificateType`・`publicAssistanceType` の根拠の法令と条番号は SEM-ENUM-03（2026-11-06 計画 N-42 で e-Gov で照合した）。

### SEM-ENUM-01 表示名

| 列挙 | 値 | 表示名 |
|---|---|---|
| `status` | `Active` | 有効 |
| `status` | `Pending` | 未確定 |
| `status` | `Inactive` | 無効 |
| `origin` | `Human` | 人が入力 |
| `origin` | `AiExtracted` | AI が抽出 |
| `origin` | `Imported` | 他のシステムから移した |
| `certainty` | `Confirmed` | 確認済み |
| `certainty` | `Hearsay` | 伝聞 |
| `certainty` | `SelfReport` | 本人の話 |
| `certainty` | `Inference` | 推測 |
| `certainty` | `Unspecified` | 確度の記載なし |
| `informantKind` | `Self` | 本人 |
| `informantKind` | `Family` | 家族・親族 |
| `informantKind` | `Agency` | 機関 |
| `informantKind` | `Neighbor` | 近隣・知人 |
| `informantKind` | `DocumentOnly` | 記録を見ただけ |
| `recordKind` | `Observation` | 観察 |
| `recordKind` | `Interview` | 聞き取り |
| `recordKind` | `Notification` | 通告・通報 |
| `recordKind` | `MeetingMinutes` | 会議録 |
| `recordKind` | `Plan` | 支援の計画 |
| `recordKind` | `Document` | 文書の要旨 |
| `riskLevel` | `LifeThreatening` | 生命に関わる |
| `riskLevel` | `Panic` | パニックを招く |
| `riskLevel` | `Discomfort` | 不快・ストレス |
| `clientRelationKind` | `Parent` | 親 |
| `clientRelationKind` | `Child` | 子 |
| `clientRelationKind` | `Spouse` | 配偶者 |
| `clientRelationKind` | `Partner` | 内縁など |
| `clientRelationKind` | `Sibling` | きょうだい |
| `clientRelationKind` | `Grandparent` | 祖父母 |
| `clientRelationKind` | `Grandchild` | 孫 |
| `clientRelationKind` | `OtherRelative` | その他の親族 |
| `clientRelationKind` | `KeyPerson` | キーパーソン |
| `clientRelationKind` | `PrimaryDoctor` | 主治医 |
| `clientRelationKind` | `Neighbor` | 近隣・知人 |
| `clientRelationKind` | `Helper` | 手伝ってくれる人 |
| `clientRelationKind` | `OtherSupporter` | その他の支える人 |
| `involvementKind` | `Consultation` | 相談 |
| `involvementKind` | `CaseManagement` | 計画・調整 |
| `involvementKind` | `ServiceProvision` | サービスの提供 |
| `involvementKind` | `Protection` | 保護・措置 |
| `involvementKind` | `Education` | 教育・保育 |
| `involvementKind` | `Medical` | 医療 |
| `involvementKind` | `Monitoring` | 見守り |
| `involvementKind` | `Guardianship` | 成年後見等 |
| `involvementKind` | `AgencyContract` | 任意代理（委任契約） |
| `involvementKind` | `Employment` | 勤め先 |
| `involvementKind` | `Administrative` | 申請・更新の手続き |
| `howEnded` | `Ongoing` | 続いている |
| `howEnded` | `Lapsed` | 途切れた |
| `howEnded` | `DeclinedByPerson` | 本人・家族が断った |
| `howEnded` | `EndedByAgency` | 機関が終えた |
| `howEnded` | `Unknown` | 未確認 |
| `howEnded` | `Transitioned` | 任意後見に移った |
| `guardianshipType` | `Guardianship` | 後見 |
| `guardianshipType` | `Curatorship` | 保佐 |
| `guardianshipType` | `Assistance` | 補助 |
| `guardianshipType` | `VoluntaryGuardianship` | 任意後見 |
| `guardianshipType` | `VoluntaryGuardianshipContracted` | 任意後見受任者 |
| `birthDatePrecision` | `Day` | 日まで |
| `birthDatePrecision` | `Month` | 月まで |
| `birthDatePrecision` | `Year` | 年まで |
| `birthDatePrecision` | `Unknown` | 不明 |
| `staffRole` | `Staff` | 職員 |
| `staffRole` | `Administrator` | 管理者 |
| `reviewDomain` | `NgAction` | 禁忌 |
| `reviewDomain` | `CarePreference` | 推奨ケア |
| `reviewDomain` | `KeyPerson` | キーパーソン |
| `reviewDomain` | `Guardianship` | 後見 |
| `reviewDomain` | `Certificate` | 手帳・受給者証 |
| `reviewDomain` | `CareRole` | 親が担ってきた役割 |
| `auditAction` | `Create` | 作成 |
| `auditAction` | `Approve` | 承認 |
| `auditAction` | `Reject` | 却下 |
| `auditAction` | `Inactivate` | 無効にした |
| `auditAction` | `LinkEvidence` | 根拠を結んだ |
| `auditAction` | `RaiseContradiction` | 食い違いを挙げた |
| `auditAction` | `ResolveContradiction` | 食い違いを裁定した |
| `auditAction` | `Read` | 読んだ |
| `auditAction` | `Purge` | 消した（廃棄） |
| `retentionDecision` | `Keep` | 残す |
| `retentionDecision` | `Delete` | 消す |
| `linkedBy` | `Gate` | 取り込みで結んだ |
| `linkedBy` | `Human` | 人が結んだ |
| `contactKind` | `Visit` | 訪問 |
| `contactKind` | `OfficeVisit` | 来所 |
| `contactKind` | `Phone` | 電話 |
| `contactKind` | `Accompaniment` | 同行 |
| `contactKind` | `Meeting` | 会議 |
| `contactKind` | `Correspondence` | 文書・メール・FAX 等のやり取り |
| `changeKind` | `Expire` | 失効 |
| `changeKind` | `Withdraw` | 取り消し |
| `changeKind` | `Handover` | 交代 |
| `effectiveness` | `Effective` | 効果があった |
| `effectiveness` | `Ineffective` | 効果がなかった |
| `effectiveness` | `Neutral` | どちらとも言えない |
| `effectiveness` | `Unknown` | 分からない |
| `priority` | `High` | 高 |
| `priority` | `Medium` | 中 |
| `priority` | `Low` | 低 |
| `certificateType` | `IntellectualDisabilityHandbook` | 療育手帳 |
| `certificateType` | `PhysicalDisabilityHandbook` | 身体障害者手帳 |
| `certificateType` | `MentalDisabilityHandbook` | 精神障害者保健福祉手帳 |
| `certificateType` | `DisabilityServiceRecipientCertificate` | 障害福祉サービス受給者証 |
| `certificateType` | `ChildDayServiceRecipientCertificate` | 通所受給者証（障害児通所支援） |
| `certificateType` | `SupportiveMedicalCareCertificate` | 自立支援医療受給者証 |
| `certificateType` | `Other` | その他 |
| `publicAssistanceType` | `PublicAssistance` | 生活保護 |
| `publicAssistanceType` | `DisabilityBasicPension` | 障害基礎年金 |
| `publicAssistanceType` | `DisabilityEmployeesPension` | 障害厚生年金 |
| `publicAssistanceType` | `SpecialDisabilityAllowance` | 特別障害者手当 |
| `publicAssistanceType` | `SpecialChildRearingAllowance` | 特別児童扶養手当 |
| `publicAssistanceType` | `Other` | その他 |
| `inferenceBasis` | `ResidenceAreaAtTheTime` | 当時の住所の区から推定 |
| `inferenceBasis` | `CurrentResidenceArea` | 今の住所の区から推定 |

### SEM-ENUM-02 原文の確度の印

取り込みの案の点検（`nest/gate/intake.py`）が、引用の直後（同じ行）の【…】から確度を決める表。上から弱い順に並べる。印に二つ以上の語が入っていたら、上にある（弱い）ほうを採る。

| 印 | 確度 |
|---|---|
| 推測 | `Inference` |
| 伝聞 | `Hearsay` |
| 未確認 | `Hearsay` |
| 本人の話 | `SelfReport` |
| 確認済み | `Confirmed` |

印の付け方（職員が原文に印を付けるときの決まり。2026-12-30 河原さん。台帳 G-126・G-127 (1)）

- 他の機関から得た内容は、口頭（電話など）・書面・職員による要約のどれでも【伝聞】
- 手帳・受給者証・年金証書など、資格や等級を示す証明書を、職員が見て確かめた事実（等級・期限など）は【確認済み】でよい。写しでもよい
- 診断書・カルテ・診療情報提供書など、他人の判断が書かれた書面の内容は、職員が見ても【伝聞】（確かめたのは「そう書いてある」ことまで）
- Claude は印を足さない・変えない。印の無い文は「確度の記載なし」のまま

### SEM-ENUM-03 手帳・受給者証と年金・手当の根拠

2026-11-06 計画 N-42 で e-Gov（法令検索 API v2）で照合した。条番号は交付・支給を定める条。`Other` は根拠を持たない。

| 列挙 | 値 | 根拠 |
|---|---|---|
| `certificateType` | `IntellectualDisabilityHandbook` | 【未照合：療育手帳は法律・政令に交付の条が無い。国の通知（昭和 48 年の厚生事務次官通知「療育手帳制度について」）と都道府県・政令市の要綱で交付される。通知・要綱は e-Gov の外で、照合していない】 |
| `certificateType` | `PhysicalDisabilityHandbook` | 身体障害者福祉法（昭和24年法律第283号）第15条（第4項で都道府県知事が交付） |
| `certificateType` | `MentalDisabilityHandbook` | 精神保健及び精神障害者福祉に関する法律（昭和25年法律第123号）第45条（第2項で都道府県知事が交付。第4項で 2 年ごとの認定） |
| `certificateType` | `DisabilityServiceRecipientCertificate` | 障害者の日常生活及び社会生活を総合的に支援するための法律（平成17年法律第123号）第22条第8項 |
| `certificateType` | `ChildDayServiceRecipientCertificate` | 児童福祉法（昭和22年法律第164号）第21条の5の7第9項 |
| `certificateType` | `SupportiveMedicalCareCertificate` | 障害者の日常生活及び社会生活を総合的に支援するための法律（平成17年法律第123号）第54条第3項（医療受給者証） |
| `publicAssistanceType` | `PublicAssistance` | 生活保護法（昭和25年法律第144号）第1条（法律の目的。保護の種類と範囲は同法の第2章以下） |
| `publicAssistanceType` | `DisabilityBasicPension` | 国民年金法（昭和34年法律第141号）第30条（支給要件） |
| `publicAssistanceType` | `DisabilityEmployeesPension` | 厚生年金保険法（昭和29年法律第115号）第47条（受給権者） |
| `publicAssistanceType` | `SpecialDisabilityAllowance` | 特別児童扶養手当等の支給に関する法律（昭和39年法律第134号）第26条の2（支給要件） |
| `publicAssistanceType` | `SpecialChildRearingAllowance` | 特別児童扶養手当等の支給に関する法律（昭和39年法律第134号）第3条（支給要件） |

- 児童福祉法 第21条の5の7 と、特別児童扶養手当等の支給に関する法律 第26条の2 は、照合の道具が「の」の付く条を引けないので、e-Gov の API から法令の全文を取って本文を確かめた
