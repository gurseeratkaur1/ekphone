#!/usr/bin/env bash
set -euo pipefail
if [[ ${1:-} != --apply && ${1:-} != --apply-sign-in ]]; then
  echo 'Use --apply for a full release or --apply-sign-in for the Cognito theme only.' >&2
  exit 2
fi
: "${AWS_REGION:?Choose the AWS region}"
callback=${CALLBACK_URL:-http://localhost:3000/callback}
export AWS_DEFAULT_REGION="$AWS_REGION"
export AWS_PAGER=""
stack=${STACK_NAME:-ekphone}
stack_output() {
  aws cloudformation describe-stacks --stack-name "$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue | [0]" --output text
}
apply_sign_in() {
  aws cognito-idp set-ui-customization --user-pool-id "$(stack_output "$stack" UserPoolId)" \
    --client-id "$1" --css file://infra/sign-in.css --image-file fileb://infra/sign-in.png \
    --query UICustomization.CSSVersion --output text
}
if [[ $1 == --apply-sign-in ]]; then
  apply_sign_in "$(stack_output "$stack" ClientId)"
  exit 0
fi
: "${DOMAIN_PREFIX:?Set a unique Cognito domain prefix}"
registry="${stack}-registry"
tag="release-$(date -u +%Y%m%d%H%M%S)"
for module in scheduling_engine/exchange.py scheduling_engine/checker.py checker/__init__.py; do
  [[ -f $module ]] || { echo "Missing $module" >&2; exit 1; }
done
docker build --platform linux/amd64 --provenance=false -t "ekphone:${tag}" .
aws cloudformation deploy --stack-name "$registry" --template-file infra/registry.yaml \
  --no-fail-on-empty-changeset
uri=$(stack_output "$registry" RepositoryUri)
repo=$(stack_output "$registry" RepositoryName)
aws ecr get-login-password | docker login --username AWS --password-stdin "${uri%%/*}"
docker tag "ekphone:${tag}" "${uri}:${tag}"
docker push "${uri}:${tag}"
digest=$(aws ecr describe-images --repository-name "$repo" --image-ids "imageTag=$tag" \
  --query 'imageDetails[0].imageDigest' --output text)
aws cloudformation deploy --stack-name "$stack" --template-file infra/backend.yaml \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset \
  --parameter-overrides "ImageUri=$uri@$digest" "CallbackUrl=$callback" \
    "DomainPrefix=$DOMAIN_PREFIX" "DemoOffsetSeconds=${DEMO_OFFSET_SECONDS:-0}" \
    "WorkerMemoryMB=${WORKER_MEMORY_MB:-10240}"
bucket=$(stack_output "$stack" WebBucket)
domain=$(stack_output "$stack" SignInDomain)
client=$(stack_output "$stack" ClientId)
apply_sign_in "$client"
npm --prefix frontend ci
VITE_COGNITO_DOMAIN="$domain" VITE_COGNITO_CLIENT_ID="$client" \
  VITE_DEMO_OFFSET_SECONDS="${DEMO_OFFSET_SECONDS:-0}" npm --prefix frontend run build
aws s3 sync frontend/dist/ "s3://$bucket/" --exclude index.html
for page in index.html callback; do
  aws s3 cp frontend/dist/index.html "s3://$bucket/$page" --content-type text/html --cache-control no-cache
done
aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].Outputs' --output table
