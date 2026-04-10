from unittest import result

import azure.functions as func
from azure.storage.blob import BlobServiceClient
from azure.cosmos import CosmosClient, exceptions
import pandas as pd
import io
import json
import os
import time
from datetime import datetime, timedelta
import bcrypt
import jwt
import requests
from urllib.parse import urlencode
import logging

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# -----------------------------
# Environment variables
# -----------------------------
COSMOS_URI = os.environ["COSMOS_URI"]
COSMOS_KEY = os.environ["COSMOS_KEY"]
COSMOS_DB_NAME = os.environ["COSMOS_DB_NAME"]
COSMOS_CACHE_CONTAINER = os.environ["COSMOS_CACHE_CONTAINER"]
COSMOS_META_CONTAINER = os.environ["COSMOS_META_CONTAINER"]
COSMOS_RECIPES_CONTAINER = os.environ["COSMOS_RECIPES_CONTAINER"]
COSMOS_USERS_CONTAINER = os.environ["COSMOS_USERS_CONTAINER"]
JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGORITHM = "HS256"
JWT_EXP_HOURS = 12
GITHUB_CLIENT_ID = os.environ["GITHUB_CLIENT_ID"]
GITHUB_CLIENT_SECRET = os.environ["GITHUB_CLIENT_SECRET"]
FRONTEND_URL = os.environ["FRONTEND_URL"]

# -----------------------------
# Cosmos DB clients
# -----------------------------
cosmos_client = CosmosClient(COSMOS_URI, credential=COSMOS_KEY)
database = cosmos_client.get_database_client(COSMOS_DB_NAME)

cache_container = database.get_container_client(COSMOS_CACHE_CONTAINER)
meta_container = database.get_container_client(COSMOS_META_CONTAINER)
recipes_container = database.get_container_client(COSMOS_RECIPES_CONTAINER)
users_container = database.get_container_client(COSMOS_USERS_CONTAINER)

# -----------------------------
# Cache helpers
# -----------------------------
def get_cached_insights():
    """Try to read the latest cached insights document from Cosmos DB."""
    try:
        return cache_container.read_item(item="latest", partition_key="latest")
    except exceptions.CosmosResourceNotFoundError:
        return None


def save_cached_insights(payload: dict):
    """Store the latest insights document in Cosmos DB."""
    document = {
        "id": "latest",
        **payload
    }
    cache_container.upsert_item(document)


def save_dataset_meta(records_analyzed: int):
    meta_doc = {
        "id": "current_dataset",
        "blob_name": os.environ.get("BLOB_NAME", "All_Diets.csv"),
        "last_processed_utc": datetime.utcnow().isoformat() + "Z",
        "records_analyzed": records_analyzed,
        "cache_status": "ready",
        "processing_mode": "blob_trigger_or_fallback_http"
    }
    meta_container.upsert_item(meta_doc)

# -----------------------------
# Core analytics logic
# -----------------------------

def rebuild_cache_from_blob():
    """
    Full rebuild pipeline:
    - read blob
    - compute insights
    - rebuild recipe index
    - save cached insights
    - save metadata
    """
    result = build_insights_from_blob()
    result["source"] = "cache"
    save_cached_insights(result)
    save_dataset_meta(result["recordsAnalyzed"])
    return result

def refresh_recipe_index(df: pd.DataFrame):
    """Rebuild the recipe_index container from the current dataframe."""
    # Optional: clear existing items first
    query = "SELECT c.id, c.diet_type FROM c"
    existing_items = list(recipes_container.query_items(
        query=query,
        enable_cross_partition_query=True
    ))

    for item in existing_items:
        try:
            recipes_container.delete_item(item=item["id"], partition_key=item["diet_type"])
        except Exception:
            pass

    recipe_docs = []

    for idx, row in df.iterrows():
        doc = {
            "id": f"recipe-{idx}",
            "diet_type": str(row.get("Diet_type", "")).strip().lower(),
            "cuisine_type": str(row.get("Cuisine_type", "")).strip().lower(),
            "protein": float(row.get("Protein(g)", 0) or 0),
            "carbs": float(row.get("Carbs(g)", 0) or 0),
            "fat": float(row.get("Fat(g)", 0) or 0),
        }

        doc["search_text"] = " ".join([
            doc["diet_type"],
            doc["cuisine_type"],
            str(doc["protein"]),
            str(doc["carbs"]),
            str(doc["fat"])
        ]).lower()

        recipe_docs.append(doc)

    for doc in recipe_docs:
        recipes_container.upsert_item(doc)


def build_insights_from_blob():
    """Read CSV from Azure Blob Storage, clean it, and compute insights."""
    start_time = time.time()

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
        raise ValueError(f"Missing required columns: {missing}")

    for col in macro_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df[macro_cols] = df[macro_cols].fillna(df[macro_cols].mean(numeric_only=True))

    #Refresh searchable recipe index    
    refresh_recipe_index(df)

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

    # Build heatmap-friendly rows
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

    return result

#-----------------------------
#Authentication helpers
#-----------------------------

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_jwt(user: dict) -> str:
    payload = {
        "sub": user["id"],
        "email": user["email"],
        "name": user["name"],
        "provider": user.get("provider", "local"),
        "exp": datetime.utcnow() + timedelta(hours=JWT_EXP_HOURS),
        "iat": datetime.utcnow()
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_jwt_token(token: str) -> dict:
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])


def get_authorization_token(req: func.HttpRequest) -> str | None:
    auth_header = req.headers.get("Authorization")
    if not auth_header:
        return None

    if not auth_header.startswith("Bearer "):
        return None

    return auth_header.replace("Bearer ", "", 1).strip()


def get_current_user_from_token(req: func.HttpRequest):
    token = get_authorization_token(req)
    if not token:
        return None, "Missing token"

    try:
        payload = decode_jwt_token(token)
        user_id = payload["sub"]

        user = users_container.read_item(item=user_id, partition_key=user_id)
        return user, None
    except jwt.ExpiredSignatureError:
        return None, "Token expired"
    except jwt.InvalidTokenError:
        return None, "Invalid token"
    except exceptions.CosmosResourceNotFoundError:
        return None, "User not found"
    except Exception as e:
        return None, str(e)


def upsert_oauth_user(name: str, email: str, provider: str = "github"):
    user_id = f"user-{email}"

    try:
        existing_user = users_container.read_item(item=user_id, partition_key=user_id)
        return existing_user
    except exceptions.CosmosResourceNotFoundError:
        user_doc = {
            "id": user_id,
            "name": name,
            "email": email,
            "provider": provider,
            "created_at": datetime.utcnow().isoformat() + "Z"
        }
        users_container.upsert_item(user_doc)
        return user_doc

# -----------------------------
# HTTP endpoint
# -----------------------------
@app.route(route="insights", methods=["GET"])
def insights(req: func.HttpRequest) -> func.HttpResponse:
    user, error = get_current_user_from_token(req)
    if error:
        return func.HttpResponse(
            json.dumps({"error": error}),
            status_code=401,
            mimetype="application/json"
        )
    try:
        # 1. Try cache first
        cached = get_cached_insights()
        if cached:
            cached["source"] = "cache"

            for field in ["_rid", "_self", "_etag", "_attachments", "_ts", "id"]:
                cached.pop(field, None)

            return func.HttpResponse(
                json.dumps(cached, indent=2),
                status_code=200,
                mimetype="application/json"
            )

        result = rebuild_cache_from_blob()
        result["source"] = "computed"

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
    
@app.route(route="recipes", methods=["GET"])
def recipes(req: func.HttpRequest) -> func.HttpResponse:
    user, error = get_current_user_from_token(req)
    if error:
        return func.HttpResponse(
            json.dumps({"error": error}),
            status_code=401,
            mimetype="application/json"
        )
    try:
        diet_type = req.params.get("dietType", "all").strip().lower()
        query_text = req.params.get("q", "").strip().lower()
        page = int(req.params.get("page", "1"))
        page_size = int(req.params.get("pageSize", "10"))

        if page < 1:
            page = 1
        if page_size < 1:
            page_size = 10

        query = "SELECT * FROM c"
        conditions = []

        if diet_type != "all":
            conditions.append(f"c.diet_type = '{diet_type}'")

        if query_text:
            conditions.append(f"CONTAINS(c.search_text, '{query_text}')")

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        items = list(recipes_container.query_items(
            query=query,
            enable_cross_partition_query=True
        ))

        total = len(items)
        start = (page - 1) * page_size
        end = start + page_size
        paged_items = items[start:end]

        # Remove Cosmos internal fields
        cleaned_items = []
        for item in paged_items:
            for field in ["_rid", "_self", "_etag", "_attachments", "_ts"]:
                item.pop(field, None)
            cleaned_items.append(item)

        response = {
            "page": page,
            "pageSize": page_size,
            "total": total,
            "items": cleaned_items
        }

        return func.HttpResponse(
            json.dumps(response, indent=2),
            status_code=200,
            mimetype="application/json"
        )

    except Exception as e:
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )
    
# -----------------------------
# Authentication endpoints
# -----------------------------
    
@app.route(route="register", methods=["POST"])
def register(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()

        name = str(body.get("name", "")).strip()
        email = str(body.get("email", "")).strip().lower()
        password = str(body.get("password", "")).strip()

        if not name or not email or not password:
            return func.HttpResponse(
                json.dumps({"error": "Name, email, and password are required"}),
                status_code=400,
                mimetype="application/json"
            )

        if len(password) < 6:
            return func.HttpResponse(
                json.dumps({"error": "Password must be at least 6 characters"}),
                status_code=400,
                mimetype="application/json"
            )

        user_id = f"user-{email}"

        # Check if user already exists
        try:
            existing_user = users_container.read_item(item=user_id, partition_key=user_id)
            if existing_user:
                return func.HttpResponse(
                    json.dumps({"error": "User already exists"}),
                    status_code=409,
                    mimetype="application/json"
                )
        except exceptions.CosmosResourceNotFoundError:
            pass

        password_hash = hash_password(password)

        user_doc = {
            "id": user_id,
            "name": name,
            "email": email,
            "password_hash": password_hash,
            "provider": "local",
            "created_at": datetime.utcnow().isoformat() + "Z"
        }

        users_container.upsert_item(user_doc)

        token = create_jwt(user_doc)

        response = {
            "message": "User registered successfully",
            "token": token,
            "user": {
                "id": user_doc["id"],
                "name": user_doc["name"],
                "email": user_doc["email"],
                "provider": user_doc["provider"]
            }
        }

        return func.HttpResponse(
            json.dumps(response),
            status_code=201,
            mimetype="application/json"
        )

    except ValueError:
        return func.HttpResponse(
            json.dumps({"error": "Invalid JSON body"}),
            status_code=400,
            mimetype="application/json"
        )
    except Exception as e:
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )
    
@app.route(route="oauth/github/start", methods=["GET"])
def github_oauth_start(req: func.HttpRequest) -> func.HttpResponse:
    try:
        redirect_uri = f"https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/oauth/github/callback"

        params = {
            "client_id": GITHUB_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email"
        }

        github_auth_url = f"https://github.com/login/oauth/authorize?{urlencode(params)}"

        return func.HttpResponse(
            status_code=302,
            headers={"Location": github_auth_url}
        )
    except Exception as e:
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )

#-----------------------------
# Login endpoint
#-----------------------------

@app.route(route="login", methods=["POST"])
def login(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()

        email = str(body.get("email", "")).strip().lower()
        password = str(body.get("password", "")).strip()

        if not email or not password:
            return func.HttpResponse(
                json.dumps({"error": "Email and password are required"}),
                status_code=400,
                mimetype="application/json"
            )

        user_id = f"user-{email}"

        try:
            user = users_container.read_item(item=user_id, partition_key=user_id)
        except exceptions.CosmosResourceNotFoundError:
            return func.HttpResponse(
                json.dumps({"error": "Invalid email or password"}),
                status_code=401,
                mimetype="application/json"
            )

        if user.get("provider") != "local":
            return func.HttpResponse(
                json.dumps({"error": "This account uses a different login provider"}),
                status_code=400,
                mimetype="application/json"
            )

        if not verify_password(password, user["password_hash"]):
            return func.HttpResponse(
                json.dumps({"error": "Invalid email or password"}),
                status_code=401,
                mimetype="application/json"
            )

        token = create_jwt(user)

        response = {
            "message": "Login successful",
            "token": token,
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "provider": user["provider"]
            }
        }

        return func.HttpResponse(
            json.dumps(response),
            status_code=200,
            mimetype="application/json"
        )

    except ValueError:
        return func.HttpResponse(
            json.dumps({"error": "Invalid JSON body"}),
            status_code=400,
            mimetype="application/json"
        )
    except Exception as e:
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )
    
#-----------------------------
# Protected endpoint to get current user info
#-----------------------------

@app.route(route="me", methods=["GET"])
def me(req: func.HttpRequest) -> func.HttpResponse:
    try:
        user, error = get_current_user_from_token(req)

        if error:
            return func.HttpResponse(
                json.dumps({"error": error}),
                status_code=401,
                mimetype="application/json"
            )

        response = {
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "provider": user["provider"]
            }
        }

        return func.HttpResponse(
            json.dumps(response),
            status_code=200,
            mimetype="application/json"
        )

    except Exception as e:
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )


#-----------------------------
# Blob trigger to refresh cache on dataset change
#-----------------------------
@app.blob_trigger(
    arg_name="inputblob",
    path="datasets/All_Diets.csv",
    connection="AzureWebJobsStorage"
)
def refresh_cache_on_blob_change(inputblob: func.InputStream):
    try:
        logging.info("Blob trigger fired for: %s", inputblob.name)
        logging.info("Blob size: %s bytes", inputblob.length)

        result = rebuild_cache_from_blob()

        logging.info(
            "Cache refresh completed successfully. Records analyzed: %s",
            result["recordsAnalyzed"]
        )

    except Exception as e:
        import logging
        logging.exception("Blob-trigger cache refresh failed: %s", str(e))
        raise


#-----------------------------
# Callback endpoint for GitHub OAuth
#-----------------------------
@app.route(route="oauth/github/callback", methods=["GET"])
def github_oauth_callback(req: func.HttpRequest) -> func.HttpResponse:
    try:
        code = req.params.get("code")
        if not code:
            return func.HttpResponse(
                json.dumps({"error": "Missing GitHub authorization code"}),
                status_code=400,
                mimetype="application/json"
            )

        redirect_uri = f"https://insights-dqcvh9dgaed8cme8.canadacentral-01.azurewebsites.net/api/oauth/github/callback"

        # Exchange code for access token
        token_response = requests.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": GITHUB_CLIENT_ID,
                "client_secret": GITHUB_CLIENT_SECRET,
                "code": code,
                "redirect_uri": redirect_uri
            }
        )

        token_data = token_response.json()
        access_token = token_data.get("access_token")

        if not access_token:
            return func.HttpResponse(
                json.dumps({"error": "Failed to obtain GitHub access token", "details": token_data}),
                status_code=400,
                mimetype="application/json"
            )

        # Get GitHub profile
        user_response = requests.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json"
            }
        )
        github_user = user_response.json()

        # Get email(s)
        email_response = requests.get(
            "https://api.github.com/user/emails",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json"
            }
        )
        email_data = email_response.json()

        primary_email = None
        if isinstance(email_data, list):
            for item in email_data:
                if item.get("primary") and item.get("verified"):
                    primary_email = item.get("email")
                    break
            if not primary_email and email_data:
                primary_email = email_data[0].get("email")

        if not primary_email:
            return func.HttpResponse(
                json.dumps({"error": "Could not retrieve GitHub email"}),
                status_code=400,
                mimetype="application/json"
            )

        name = github_user.get("name") or github_user.get("login") or "GitHub User"

        user_doc = upsert_oauth_user(name=name, email=primary_email, provider="github")
        token = create_jwt(user_doc)

        redirect_url = f"{FRONTEND_URL}?token={token}"

        return func.HttpResponse(
            status_code=302,
            headers={"Location": redirect_url}
        )

    except Exception as e:
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json"
        )
    
