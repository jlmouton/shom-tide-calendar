#!/bin/bash
set -e

# Configuration
SERVICE_NAME="shom-tide-webcal"
REGION="europe-west1" # Change this if you prefer a different region
PROJECT="shom-tide-webcal"
echo "Deploying $PROJECT/$SERVICE_NAME to Google Cloud Run in $REGION..."

gcloud config set project $PROJECT
gcloud run deploy $SERVICE_NAME \
  --source . \
  --region $REGION \
  --allow-unauthenticated \
  --concurrency 80 \
  --memory 256Mi \
  --cpu 1

echo "Deployment complete!"
