#!/bin/sh
# Put the service on AWS, or take all of it away. Run it in AWS CloudShell, signed in as yourself.
#
#   scripts/aws.sh up       run every test, then deploy
#   scripts/aws.sh page     build the web page for this stack, as page/page.zip, to upload to Amplify
#   scripts/aws.sh down     delete everything that `up` made
#   scripts/aws.sh plan     show the account's plan and the credits left
#
# `up` stops unless AWS says the account is on the Free plan, because AWS can't bill a Free plan.
set -eu

STACK=refund-agent
REGION=${AWS_REGION:-ap-south-1}
PAGE=${PAGE_ORIGIN:-http://localhost:3000}  # the address Amplify gives the page
MODEL=${MODEL_ID:-apac.amazon.nova-lite-v1:0}

plan() {
    aws freetier get-account-plan-state --region us-east-1 --query "$1" --output text
}

output() {
    aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" --output text \
        --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue"
}

case "${1:-}" in
plan)
    plan '[accountPlanType, accountPlanStatus, accountPlanRemainingCredits.amount, accountPlanExpirationDate]'
    ;;
up)
    state=$(plan '[accountPlanType, accountPlanStatus]' | tr '\t' ' ')
    if [ "$state" != "FREE ACTIVE" ]; then
        echo "Stopped. The account plan is \"$state\", not \"FREE ACTIVE\", so this could cost money." >&2
        exit 1
    fi
    python3 -m venv .venv
    . .venv/bin/activate
    pip install --quiet -e ".[dev]"
    make release
    sam build
    sam deploy --stack-name "$STACK" --region "$REGION" --resolve-s3 \
        --capabilities CAPABILITY_IAM --no-confirm-changeset --no-fail-on-empty-changeset \
        --parameter-overrides "ModelId=$MODEL" "PageOrigin=$PAGE"
    echo "Ready at $(output ApiUrl)"
    ;;
page)
    url=$(output ApiUrl)
    cd page
    npm ci --silent
    VITE_API_URL=$url npm run build
    rm -f page.zip
    (cd dist && zip -qr ../page.zip .)
    echo "Upload page/page.zip to Amplify, then run: PAGE_ORIGIN=https://<its address> scripts/aws.sh up"
    ;;
down)
    sam delete --stack-name "$STACK" --region "$REGION" --no-prompts
    # SAM keeps uploaded code in a bucket of its own, in a second stack.
    sam delete --stack-name aws-sam-cli-managed-default --region "$REGION" --no-prompts
    echo "Delete the Amplify app by hand if you made one."
    echo "Gone. Nothing else from this project is left in $REGION."
    ;;
*)
    sed -n '2,9p' "$0"
    exit 2
    ;;
esac
