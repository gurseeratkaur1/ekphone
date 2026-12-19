#!/usr/bin/env bash
set -euo pipefail
if [[ ${1:-} != --apply ]]; then
  echo 'After AWS deployment approval, run from the project root with --apply.' >&2
  exit 2
fi
: "${AWS_REGION:?Choose the AWS region}"
: "${CALLBACK_URL:?Set the HTTPS OAuth callback}"
: "${DOMAIN_PREFIX:?Set a unique Cognito domain prefix}"
export AWS_DEFAULT_REGION="$AWS_REGION"
export AWS_PAGER=""
stack=${STACK_NAME:-ekphone}
registry="${stack}-registry"
tag="release-$(date -u +%Y%m%d%H%M%S)"
if [[ ! -f integrations/scheduling_engine/exchange.py && ! -d integrations/scheduling_engine/exchange ]]; then
  echo 'Missing integrations/scheduling_engine with exchange module.' >&2
  exit 1
fi
if [[ ! -f integrations/checker.py && ! -d integrations/checker ]]; then
  echo 'Missing integrations/checker.py or checker package.' >&2
  exit 1
fi
docker build --platform linux/amd64 --provenance=false -t "ekphone:${tag}" .
aws cloudformation deploy --stack-name "$registry" --template-file infra/registry.yaml \
  --no-fail-on-empty-changeset
registry_output() {
  aws cloudformation describe-stacks --stack-name "$registry" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text
}
uri=$(registry_output RepositoryUri)
repo=$(registry_output RepositoryName)
aws ecr get-login-password | docker login --username AWS --password-stdin "${uri%%/*}"
docker tag "ekphone:${tag}" "${uri}:${tag}"
docker push "${uri}:${tag}"
digest=$(aws ecr describe-images --repository-name "$repo" --image-ids "imageTag=$tag" \
  --query 'imageDetails[0].imageDigest' --output text)
aws cloudformation deploy --stack-name "$stack" --template-file infra/backend.yaml \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset \
  --parameter-overrides "ImageUri=$uri@$digest" "CallbackUrl=$CALLBACK_URL" \
    "DomainPrefix=$DOMAIN_PREFIX" "DemoOffsetSeconds=${DEMO_OFFSET_SECONDS:-0}" \
    "WorkerMemoryMB=${WORKER_MEMORY_MB:-10240}"
aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].Outputs' --output table
