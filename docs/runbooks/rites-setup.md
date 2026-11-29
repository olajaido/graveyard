# Runbook: set up the Graveyard Rites app on an env (weekend-rites)

The rites function reads one secret, the private key of the **Graveyard Rites** GitHub App, and one parameter, its app ID. Terraform makes the empty container and the parameter (`UNSET`); you put the values in by hand. The key is never printed, never in a file in the repository and never in a command line argument: it goes in from a file with `file://`.

**Preconditions**
- The app has Contents (read and write), Pull requests (read and write) and Metadata (read-only), no webhook, no other permission, and is installed on `olajaido/haunted-house` only (WR-GH-1, WR-GH-2).
- The branch is merged and CI has applied the env (the secret container and the parameter exist).
- The private key is in `~/.graveyard-keys/rites.pem` as the raw text GitHub gave you (`-----BEGIN RSA PRIVATE KEY-----`). Check the permissions: `chmod 600 ~/.graveyard-keys/rites.pem`.

## 1. Put the key in the secret (dev)
```sh
aws secretsmanager put-secret-value \
  --secret-id graveyard/dev/github/rites \
  --secret-string file://~/.graveyard-keys/rites.pem
```
Check it **without reading the value**: `aws secretsmanager describe-secret --secret-id graveyard/dev/github/rites --query '{changed:LastChangedDate,versions:VersionIdsToStages}'` shows a version labelled `AWSCURRENT`. Never run `get-secret-value` for this secret.

## 2. Set the app ID (dev)
The app ID is the number on the app's settings page ("App ID"). It is an identifier, not a secret.
```sh
aws ssm put-parameter --name /graveyard/dev/github/rites/app-id --type String --overwrite --value <APP_ID>
```

## 3. Check the flag and the limits (dev)
```sh
aws ssm get-parameter --name /graveyard/dev/flags/rites --query Parameter.Value --output text      # on in dev
aws ssm get-parameter --name /graveyard/dev/rites/allowed-repos --query Parameter.Value --output text   # olajaido/haunted-house
aws ssm get-parameter --name /graveyard/dev/rites/pr-enabled --query Parameter.Value --output text      # true
```
In prod the flag is `off` until you turn it on (`aws ssm put-parameter --name /graveyard/prod/flags/rites --type String --overwrite --value on`).

## 4. Try it
```sh
API=https://api.dev.lastrites.dev
curl -s $API/v1/features
SCAN=$(curl -s -X POST $API/v1/scans -H 'content-type: application/json' \
  -d '{"source":{"type":"github","repo":"olajaido/haunted-house"}}' | jq -r .scanId)
curl -s $API/v1/scans/$SCAN | jq .status        # repeat until "COMPLETE"
curl -s -X POST $API/v1/scans/$SCAN/rites -H 'content-type: application/json' \
  -d '{"purl":"pkg:npm/querystring@0.2.1","type":"reincarnate"}' | jq '{riteId,class,lockfile:.lockfile.mode,prEligible,files:[.files[].path]}'
```
Then open `https://dev.lastrites.dev`, scan `olajaido/haunted-house`, open the certificate of `querystring` or `argparse`, press **Prepare the last rites**, read the diff, tick the box, press **Open draft PR**. Expect one draft pull request on `olajaido/haunted-house` from a branch `graveyard/reincarnate/...`, base `main`. Press the button twice (or call the route twice): the same pull request comes back. Close the pull request and delete the branch afterwards.

## 5. Stop it
- Pull requests only: `aws ssm put-parameter --name /graveyard/dev/rites/pr-enabled --type String --overwrite --value false` (plans still work).
- Everything: `aws ssm put-parameter --name /graveyard/dev/flags/rites --type String --overwrite --value off` (the routes answer 404 and the panel disappears), or the kill switch (`/graveyard/<env>/kill-switch` = `true`).

## 6. Rotate the key (every 90 days)
Generate a new key on the app's page, repeat step 1 with the new file, then delete the old key on GitHub and the file from disk. The function reads the secret on every call, so nothing needs a restart.
