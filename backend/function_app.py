import azure.functions as func
from azure.storage.blob import BlobServiceClient
import pandas as pd
import io
import json
import os
import time
from datetime import datetime

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

@app.route(route="insights", methods=["GET"])
def insights(req: func.HttpRequest) -> func.HttpResponse:
    start_time = time.time()

    try:
        # Read settings from Azure Function configuration
        connection_string = os.environ["AzureWebJobsStorage"]
        container_name = os.environ.get("BLOB_CONTAINER_NAME", "datasets")
        blob_name = os.environ.get("BLOB_NAME", "All_Diets.csv")

        # Connect to Azure Blob Storage
        blob_service_client = BlobServiceClient.from_connection_string(connection_string)
        container_client = blob_service_client.get_container_client(container_name)
        blob_client = container_client.get_blob_client(blob_name)

        # Download CSV from Azure Blob
        stream = blob_client.download_blob().readall()
        df = pd.read_csv(io.BytesIO(stream))

        # Basic cleaning
        macro_cols = ["Protein(g)", "Carbs(g)", "Fat(g)"]
        required_cols = ["Diet_type", "Cuisine_type", *macro_cols]

        missing = [col for col in required_cols if col not in df.columns]
        if missing:
            return func.HttpResponse(
                json.dumps({"error": f"Missing required columns: {missing}"}),
                status_code=400,
                mimetype="application/json"
            )

        for col in macro_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df[macro_cols] = df[macro_cols].fillna(df[macro_cols].mean(numeric_only=True))

        # Main analytics
        avg_macros = (
            df.groupby("Diet_type")[macro_cols]
            .mean()
            .reset_index()
            .rename(columns={
                "Protein(g)": "protein",
                "Carbs(g)": "carbs",
                "Fat(g)": "fat"
            })
        )

        diet_distribution = (
            df["Diet_type"]
            .value_counts()
            .reset_index()
        )
        diet_distribution.columns = ["diet_type", "count"]

        scatter_data = df[[
            "Diet_type",
            "Cuisine_type",
            "Protein(g)",
            "Carbs(g)"
        ]].copy()

        scatter_data = scatter_data.rename(columns={
            "Diet_type": "diet_type",
            "Cuisine_type": "cuisine_type",
            "Protein(g)": "protein",
            "Carbs(g)": "carbs"
        })

        # Build heatmap-friendly format
        heatmap_rows = []
        for _, row in avg_macros.iterrows():
            heatmap_rows.append({
                "diet_type": row["Diet_type"],
                "metric": "Protein",
                "value": row["protein"]
            })
            heatmap_rows.append({
                "diet_type": row["Diet_type"],
                "metric": "Carbs",
                "value": row["carbs"]
            })
            heatmap_rows.append({
                "diet_type": row["Diet_type"],
                "metric": "Fat",
                "value": row["fat"]
            })

        execution_time_ms = round((time.time() - start_time) * 1000, 2)

        result = {
            "executionTimeMs": execution_time_ms,
            "lastUpdatedUtc": datetime.utcnow().isoformat() + "Z",
            "recordsAnalyzed": int(len(df)),
            "avgMacros": avg_macros.to_dict(orient="records"),
            "dietDistribution": diet_distribution.to_dict(orient="records"),
            "scatterData": scatter_data.head(200).to_dict(orient="records"),
            "heatmapData": heatmap_rows
        }

        return func.HttpResponse(
            json.dumps(result, indent=2),
            status_code=200,
            mimetype="application/json"
        )

    except Exception as e:
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )