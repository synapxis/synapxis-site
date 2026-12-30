# 成果物の機械チェックと反映前の関門

目で見るのは論旨と表現だけにするための道具。保存済みの作法のうち、機械で判定できるものをここに移す。

## 1. 成果物チェック（記事・スライド・文書）

```
python3 tools/check/synapxis_check.py 対象ファイル --kind article|slide|contract|external|internal
```

- HTML・PPTX・DOCX・MD/TXT に対応。NG が1件でもあれば終了コード 1
- 規則は `rules.yaml`（一般規則）。社名・顧客名・機密の数値は公開リポジトリに置かず、
  非公開の `private_rules.yaml` を `SYNAPXIS_PRIVATE_RULES` で渡す
- PPTX は本文 13pt 未満を NG にする。次は対象外：下端の脚注・用語解説、下半分に置いた 10.5pt 以下の注記、
  「母数」「出典」「注」「※」などで始まる注記、表紙と締めのスライド、上端の短いラベル（章名・CONFIDENTIAL）
- 送付先の社名は「他社名」「顧客の実名」から外す。`--recipient '（社名）|（英字表記）'` で明示するか、
  ファイル名 `SynapXis_<顧客コード>_` と非公開の規則の `recipients` の対応から自動で引く
- 契約書（--kind contract）は語の近接重複を見ない（同じ語の繰り返しで特定するのが契約書の作法のため）
- DOCX はコメントを全件列挙し、相手宛てか・手の内が透けないかの確認を促す

規則を足すときは、指摘を受けたその場で `rules.yaml` に1行足す。記憶に書くより確実に効く。

## 2. 記事を反映する前の関門

```
python3 tools/check/site_gate.py                  # origin/main との差分
python3 tools/check/site_gate.py --base HEAD~1    # 直前の版と
python3 tools/check/site_gate.py --all            # 全記事
```

見るもの:
- 数値の出入り（消えた数字・増えた数字）。記事は納品物ではないので、誤りは正しい値に直す（理由をプルリクエストに書く）。クライアント納品物の数値は差し替えない
- 消えた文の一覧
- **先祖返り**：過去の版で消した文が戻っていたら NG（古いファイルで上書きした事故の検出）
- リンク切れ・シェア画像・サイトマップと一覧への掲載・公開フォルダの不要ファイル
- 明暗×PC・スマホでの横はみ出し（Playwright がある場合）

## 3. 反映の手順

1. 記事の変更はブランチで行い、プルリクエストにする（main に直接 push しない）
2. プルリクエストで `insights-gate` が自動で走る。NG があればマージできない
3. 一斉に差し替えない。1本ずつ（多くても数本ずつ）プルリクエストにする
4. 戻すときはプルリクエストを Revert するだけで前の版に戻る

GitHub の Settings → Branches で main に「Require a pull request」と
「Require status checks: insights-gate」を設定すると、関門を通らない反映ができなくなる。
