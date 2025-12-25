import base64
import logging
from typing import Any, Dict, Literal, Optional, cast

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

AuthMethod = Literal["basic", "oauth", "bypass"]


class SAPClient:
    def __init__(self) -> None:
        self.base_url: str = settings.SAP_BASE_URL
        self.username: str = settings.SAP_USERNAME
        self.password: str = settings.SAP_PASSWORD
        self.client_id: str = settings.SAP_CLIENT
        self.client_secret: str = settings.SAP_SECRET
        self.auth_method: AuthMethod = cast(
            AuthMethod, settings.SAP_AUTH_METHOD
        )  # basic | oauth | bypass

        # cache
        self._auth_token: Optional[str] = None  # OAuth token
        self._csrf_token: Optional[str] = None  # CSRF token
        self._cookies: Optional[httpx.Cookies] = None  # session cookies

    # =======================================================
    # AUTH
    # =======================================================
    def _get_oauth_token(self) -> str:
        """TODO: Implement real OAuth2.0 token retrieval"""
        if not self._auth_token:
            raise RuntimeError("OAuth token retrieval not implemented yet")
        return self._auth_token

    def _build_headers(self, method: str = "GET") -> Dict[str, str]:
        headers: Dict[str, str] = {"Accept": "application/json"}

        # auth
        if self.auth_method == "basic":
            basic_str = f"{self.username}:{self.password}"
            basic_token = base64.b64encode(basic_str.encode("latin-1")).decode()
            headers["Authorization"] = f"Basic {basic_token}"

        elif self.auth_method == "oauth":
            headers["Authorization"] = f"Bearer {self._get_oauth_token()}"

        elif self.auth_method == "bypass":
            logger.warning("Bypassing authentication for SAP request")

        # method with body
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            headers["Content-Type"] = "application/json"
            if self._csrf_token:
                headers["X-CSRF-Token"] = self._csrf_token

        return headers

    # =======================================================
    # CSRF TOKEN MANAGEMENT
    # =======================================================
    async def _fetch_csrf_token(self, endpoint: str = "") -> None:
        """Fetch CSRF token + cookies from SAP"""
        url = f"{self.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        headers = self._build_headers("GET")
        headers["X-CSRF-Token"] = "Fetch"

        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=headers, timeout=30)
            resp.raise_for_status()

            self._csrf_token = resp.headers.get("x-csrf-token")
            self._cookies = resp.cookies

            logger.info(
                f"Fetched CSRF token: {bool(self._csrf_token)}, "
                f"cookies: {len(self._cookies) if self._cookies else 0}"
            )

    # =======================================================
    # REQUEST WRAPPER
    # =======================================================
    async def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> httpx.Response:
        url = f"{self.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        headers = self._build_headers(method)

        safe_headers = {
            k: ("***" if k.lower() == "authorization" else v)
            for k, v in headers.items()
        }
        logger.info(f"SAP Request: {method} {url}")
        logger.debug(f"Headers: {safe_headers}")
        if params:
            logger.debug(f"Params: {params}")
        if data:
            logger.debug(f"Body: {data}")

        async with httpx.AsyncClient(cookies=self._cookies) as client:
            resp = await client.request(
                method,
                url,
                headers=headers,
                params=params or {},
                json=data,
                timeout=60,
            )

            # if CSRF token expired -> refetch and retry once
            if resp.status_code == 403 and method.upper() in {
                "POST",
                "PUT",
                "PATCH",
                "DELETE",
            }:
                logger.warning("CSRF token may have expired, refetching...")
                await self._fetch_csrf_token(endpoint)
                headers = self._build_headers(method)
                resp = await client.request(
                    method,
                    url,
                    headers=headers,
                    params=params or {},
                    json=data,
                    timeout=60,
                )

            try:
                resp.raise_for_status()
            except httpx.HTTPStatusError as e:
                logger.error(f"SAP request failed: {e.response.text}")
                raise

            return resp

    # =======================================================
    # PUBLIC METHODS
    # =======================================================
    async def get(
        self, endpoint: str, params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        resp = await self._request("GET", endpoint, params=params)
        return resp.json()

    async def post(
        self,
        endpoint: str,
        data: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self._csrf_token:
            await self._fetch_csrf_token(endpoint)
        resp = await self._request("POST", endpoint, params=params, data=data)
        return resp.json()

    async def put(
        self,
        endpoint: str,
        data: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self._csrf_token:
            await self._fetch_csrf_token(endpoint)
        resp = await self._request("PUT", endpoint, params=params, data=data)
        return resp.json()

    async def patch(
        self,
        endpoint: str,
        data: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self._csrf_token:
            await self._fetch_csrf_token(endpoint)
        resp = await self._request("PATCH", endpoint, params=params, data=data)
        return resp.json()
