# minutes-agent CI / Terraform 作業報告（2026-12-23）

Draft PR: https://github.com/hinapupil/minutes-agent/pull/89
（ブランチ `claude/terraform-ci-deploy-drift-nvb5uv`、`wip/minutes-ci-1223` と同じ 8ef4d88 から）

## 結果

- #63: Cloud Run 2 サービスに `ignore_changes`（image のみ）を追加した。PR は `Closes #63`。
- #52: paths フィルタは有効化していない。#83 で push トリガーが止まっており、`paths` は効く場所がない。復活手順のコメントにフィルタを残した。issue は閉じない（`Refs #52`）。
- マージ、Ready 化、クラウド資格情報の使用はしていない。実環境への `terraform apply` / `plan` もしていない。`terraform test` の中の plan / apply は、手元で mock provider に対して実行したもので、GCP には接続していない。

## 要判断

### 1. #89 の CI（python ジョブ）が赤い
main も同じ mypy エラーで失敗している。修正は既存の #88 にある（#88 の python ジョブは success）。

- **推奨: #88 を先にマージし、そのあと #89 に main を取り込む。** 理由: 同じ直しを二重に持たずに済む。代償: #88 の依存下限の判断も先に必要になる。
- #89 に同じ 1 行を足す: すぐ緑になる。代償: 無関係な変更が混ざる。

### 2. #52 をどう閉じるか
- **推奨: 手動実行のみを保ち、基盤を復活させるときに paths も戻す。** 理由: GCP プロジェクトは削除済みで、今は症状が起きない。代償: issue が開いたまま残り、復活時に手で書き戻す。この PR がコメントを編集したため、`git revert 270e990` は `deploy.yml` で競合する（試して確認、他のファイルは競合なし）。`on:` は手で書き戻す。
- 今すぐ push + paths を戻す: issue は閉じられる。代償: 基盤が無いので、対象パスのマージのたびに deploy が失敗する見込み。#83 の判断を覆す。
- API と Bot のジョブを分け、変更がある側だけ更新する: Bot の無駄な再起動がさらに減る。代償: 変更が大きく、基盤が無いので確認できない。

### 3. #63 の方式
- **推奨（実装済み）: `ignore_changes`。** 理由: deploy は CI、apply は手動という今の運用のまま直る。代償: `image_tag` を変えて apply しても、既存サービスのイメージは変わらない。
- deploy.yml から SHA を渡して apply する: Terraform が唯一の管理元になる。代償: deploy 用 SA に state と広い IAM 権限が要り、tfvars 相当の値を CI に持たせる必要がある。

## テストの出力

修正前（`terraform -chdir=infra test`）:

```
tests/image_drift.tftest.hcl... in progress
  run "deployed_by_ci"... pass
  run "terraform_keeps_ci_image"... fail
Error: Test assertion failed
  on tests/image_drift.tftest.hcl line 31, in run "terraform_keeps_ci_image":
  31:     condition     = endswith(google_cloud_run_v2_service.agent.template[0].containers[0].image, ":0123abc")
    ├────────────────
    │ google_cloud_run_v2_service.agent.template[0].containers[0].image is "asia-northeast1-docker.pkg.dev/test-project/minutes-agent/api:latest"
agent image was reverted to
asia-northeast1-docker.pkg.dev/test-project/minutes-agent/api:latest
Error: Test assertion failed
  on tests/image_drift.tftest.hcl line 36, in run "terraform_keeps_ci_image":
  36:     condition     = endswith(google_cloud_run_v2_service.interactions.template[0].containers[0].image, ":0123abc")
    ├────────────────
    │ google_cloud_run_v2_service.interactions.template[0].containers[0].image is "asia-northeast1-docker.pkg.dev/test-project/minutes-agent/api:latest"
interactions image was reverted to
asia-northeast1-docker.pkg.dev/test-project/minutes-agent/api:latest
tests/image_drift.tftest.hcl... tearing down
tests/image_drift.tftest.hcl... fail
Failure! 1 passed, 1 failed.
```

修正後:

```
tests/image_drift.tftest.hcl... in progress
  run "deployed_by_ci"... pass
  run "terraform_keeps_ci_image"... pass
tests/image_drift.tftest.hcl... tearing down
tests/image_drift.tftest.hcl... pass

Success! 2 passed, 0 failed.
```

その他（手元、Python 3.13.18、Terraform 1.17.3、google provider 6.50.0）:

- `terraform validate`: Success / `fmt -check -recursive`: 0
- `checkov`: Passed 68, Failed 0, Skipped 5
- `actionlint deploy.yml`: 0
- `ruff`: All checks passed / `pytest`: 58 passed / `unittest`: 58 tests OK
- `mypy`: 1 件失敗（上の要判断 1）
- PR の CI（5c6d6e6）: checkov・gitleaks・pip-audit・CodeQL は success、python は failure

## 未確認

- 実サービスへの plan は見ていない。テストは mock provider なので、確かめたのは `ignore_changes` の動きだけ。
- `gcloud run deploy` が `client` などを書き換えて、イメージ以外の差分が出るかは未確認。
- `infra/tests/image_drift.tftest.hcl` は CI に組み込んでいないので、自動では回らない。
- PR のイベント監視（subscribe）はしていない。
