# Deploying to AWS serverless

> **Status:** `template.yaml` passes `cfn-lint`, and the WebSocket handler and the
> parallel judging path are tested locally with fakes. The stack has **not** been
> built or deployed yet. Expect to fix something on the first run, and use a
> non-production database until the checks in step 6 pass.

## Cost

Nothing here bills by the hour: no server, NAT gateway, load balancer or public
IP. Estimates at list price for little or no traffic:

| Item | Monthly |
|---|---|
| Lambda (1M requests and 400,000 GB-seconds are free each month) | $0 |
| HTTP API, WebSocket API, DynamoDB, logs | cents |
| ECR storage for the images (estimated 3-6 GB at about $0.10/GB) | under $1 |
| Database (stays where it is, for example Neon's free plan) | unchanged |

Compare with an always-on EC2 server: about $36 for a `t3.medium` or $67 for a
`t3.large`, including its disk and public IP. OpenAI usage is billed separately
either way.

The trade-off is cold starts: after an idle period the first request takes a few
seconds, and the first Java, Go or Rust run longer.

**Keep it cheap:** do not add a NAT gateway, Aurora, provisioned concurrency,
AWS WAF (several dollars a month) or Secrets Manager (charged per secret) unless
you decide the benefit is worth a fixed fee.

## What gets created

```
Browser ──HTTPS──► HTTP API ──► auth / get / interview / ai / evaluation Lambdas ──► PostgreSQL
   │                                                          │                  └► OpenAI
   │                                                          └─invoke─► 7 runner Lambdas
   │                                                                    (VPC with no internet)
   └────WSS─────► WebSocket API ──► collab Lambda ──► DynamoDB
```

| Docker Compose | Serverless |
|---|---|
| `api_gateway` | HTTP API routes (the service is not deployed) |
| HTTP services | Same code, run by the Lambda Web Adapter |
| `*_runner` containers | One Lambda each, invoked directly (`RUNNER_MODE=lambda`) |
| `collaboration_service` + Redis | `collab_ws/handler.py` + DynamoDB |
| Weaviate, gRPC | Off. Search is keyword search and judging reads the database |

## 1. Prerequisites

You need an AWS account, the AWS CLI, the SAM CLI and a working Docker engine.

```powershell
winget install Amazon.AWSCLI
```

```powershell
winget install Amazon.SAM-CLI
```

Docker needs hardware virtualization. If Docker Desktop reports that it is
missing, either enable virtualization in the BIOS and run `wsl --install`, or do
steps 4 and 5 on a temporary EC2 instance (Amazon Linux or Ubuntu, x86_64,
`t3.large`, 60 GB disk, with Docker and SAM installed). Commit and push first so
the instance can clone the code.

Sign in with an IAM user or SSO profile that may create IAM roles, Lambda, API
Gateway, VPC, DynamoDB, ECR and CloudFormation resources. Do not use the root
account.

```powershell
aws configure sso
```

```powershell
aws sts get-caller-identity
```

## 2. Prepare the database

Keep your existing PostgreSQL if Lambda can reach it over the internet. Use its
**pooled** connection string if the provider offers one, since every Lambda
instance opens its own connections.

**Neon** works as it is: use the pooled string (its host contains `-pooler`) with
`sslmode=require`, and deploy in the AWS region closest to your Neon project.
After Neon has been idle and suspended, the first request is a little slower.

Back it up, then apply the schema. It is safe to run again, and it converts an
older `submissions` table.

```powershell
pg_dump "$env:DATABASE_URL" -f backup.sql
```

```powershell
psql "$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f db/schema.sql
```

Optionally add the three sample problems:

```powershell
psql "$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f db/seed.sql
```

Submissions are only as strict as your tests: add rows to `hidden_testcases` for
your own problems.

(Aurora is not covered: the web Lambdas would have to join a VPC and pay for a NAT
gateway to reach OpenAI.)

## 3. Secrets

Create a new signing key. Changing it signs everyone out.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`sam deploy` asks for the database URL, this key and your OpenAI key. They are
stored as Lambda environment variables, so anyone who can read the function
configuration can read them. Move them to Secrets Manager if that is too broad.

## 4. Build

From the repository root. The first build downloads several gigabytes.

```powershell
sam build --template deploy/aws/template.yaml
```

## 5. Deploy

```powershell
sam deploy --guided
```

- Stack name: `coding-interview`. Pick a region close to your database.
- `AllowedOrigin`: your frontend origin, with no trailing slash.
- `AlertEmail`: your email, to be warned at 80% of `MonthlyBudgetUsd` (default 5).
- Create managed ECR repositories: **yes**.
- Allow IAM role creation: **yes**.
- "... has no authentication. Is this okay?": **yes**. The services check the
  token themselves, and sign-in and problem browsing are public by design.

Note the `ApiUrl` and `CollabUrl` outputs. Later deployments are `sam build`
followed by `sam deploy`.

Lambda function names `coding-<language>-runner` are fixed, so deploy only one
copy of this stack per account and region.

## 6. Check it

```powershell
$api = "https://YOUR-ID.execute-api.YOUR-REGION.amazonaws.com"
```

```powershell
Invoke-RestMethod "$api/get/problems-set/"
```

```powershell
$body = @{ language = "python"; code = "class Solution:`n    def sumArray(self, nums):`n        return sum(nums)" } | ConvertTo-Json
```

```powershell
Invoke-RestMethod "$api/problems/1/run" -Method Post -ContentType application/json -Body $body
```

(Use the id of the "Sum of Array" problem if it is not 1.)

**Confirm the runners have no internet access** before letting anyone use it:

```powershell
'{"filename":"main.py","source":"import urllib.request\nprint(urllib.request.urlopen(\"https://example.com\", timeout=1).status)","input":""}' | Set-Content -Encoding ascii payload.json
```

```powershell
aws lambda invoke --function-name coding-python-runner --cli-binary-format raw-in-base64-out --payload file://payload.json result.json; Get-Content result.json
```

The result must **not** have `"status": "ok"`. Then run one solution in each
language you offer, sign in, submit, and open an interview in two browsers to
check live code sharing.

Logs:

```powershell
sam logs --stack-name coding-interview --tail
```

## 7. Point the frontend at it

In the frontend's `src/environments/environment.prod.ts`, set `apiGatewayUrl` to
`ApiUrl` and `collabUrl` to `CollabUrl`, then redeploy the site.

## 8. Stop paying for old images

Every deployment stores new images. Keep only the last two per function. Check
the list first, so the policy only touches this stack's repositories:

```powershell
$repos = (aws ecr describe-repositories --query "repositories[?starts_with(repositoryName, 'codinginterview')].repositoryName" --output text) -split "\s+" | Where-Object { $_ }; $repos
```

```powershell
'{"rules":[{"rulePriority":1,"selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":2},"action":{"type":"expire"}}]}' | Set-Content -Encoding ascii lifecycle.json
```

```powershell
foreach ($r in $repos) { aws ecr put-lifecycle-policy --repository-name $r --lifecycle-policy-text file://lifecycle.json }
```

## 9. Shut down the EC2 server

The savings start only now. Do this after step 6 passes and the live frontend
uses the new URLs.

1. **Check where the server keeps its data.** On the server, look at
   `DATABASE_URL` in `.env`. If it points to `db` (a container on that machine),
   dump it with `pg_dump` and load it into your new database first.
2. Copy off anything else you want (`.env`, Caddy configuration).
3. **Stop** the instance and use the app for a few days. A stopped instance still
   pays for its disk and any Elastic IP.
4. **Terminate** it, then check that nothing is left: EBS volumes, snapshots,
   AMIs and Elastic IP addresses (release them). Termination cannot be undone.
5. A week later, check Cost Explorer for charges that are still running.

If the temporary build instance from step 1 exists, terminate that too.

## Before real users

- **Concurrency quota.** One submission runs up to 5 runner Lambdas at once. New
  accounts can be limited to 10 concurrent executions, so two people submitting
  together would see "Code runner is unavailable". Request an increase in
  Service Quotas.
- **Rate limits are weaker.** The per-IP limits lived in `api_gateway`. The
  template only throttles each route as a whole. For per-IP limits (login
  guessing, AI cost), put CloudFront with AWS WAF in front.
- **Abuse costs money.** Each route is capped at 5 requests a second, which
  limits but does not prevent a bot running up a bill. Set `AlertEmail`, and
  set a monthly limit in your OpenAI account.
- **Anyone can register as an interviewer.** Change that if it matters to you.

## Limits of this design

- API Gateway gives up after 30 seconds. Cold starts for Java, Go and Rust are
  the likeliest cause of a timeout. Retry once, then raise memory.
- Live code sharing is limited to about 32 KB per message.
- User code runs with the runner role's temporary credentials in reach. That role
  can only write logs and attach the VPC (which the function code is denied), so
  do not give it anything else.
- Lambda reuses environments. The handler kills leftover processes and empties
  `/tmp` after each run, which is weaker than a fresh machine per run.

## Removing it

```powershell
sam delete --stack-name coding-interview
```

Deleting the VPC can take several minutes while AWS releases network interfaces.
The database is not touched.
