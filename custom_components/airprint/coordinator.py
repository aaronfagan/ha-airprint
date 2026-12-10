from __future__ import annotations

import logging
from datetime import timedelta

import aiohttp
from aiohasupervisor.models import AddonsOptions
from homeassistant.components.hassio import get_supervisor_client
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.hassio import is_hassio
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)


class AirPrintCoordinator(DataUpdateCoordinator):
    def __init__(self, hass: HomeAssistant, host: str, port: int) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
        )
        self._url = f"http://{host}:{port}/status.json"
        self._session = async_get_clientsession(hass)
        self.slug: str | None = None
        self.discovered: list[str] = []

    async def _async_update_data(self) -> dict:
        try:
            async with self._session.get(
                self._url, timeout=aiohttp.ClientTimeout(total=15)
            ) as response:
                response.raise_for_status()
                data = await response.json(content_type=None)
        except Exception as err:
            raise UpdateFailed(f"Cannot reach the AirPrint add-on: {err}") from err

        self.slug = data.get("slug") or self.slug
        self.discovered = data.get("discovered", [])

        return {printer["device"]: printer for printer in data.get("printers", [])}

    def _supervisor(self):
        if not is_hassio(self.hass):
            raise RuntimeError("Not running under the Home Assistant Supervisor")
        return get_supervisor_client(self.hass).addons

    async def async_get_options(self) -> dict:
        if not self.slug:
            return {}
        info = await self._supervisor().addon_info(self.slug)
        return dict(info.options or {})

    async def async_get_printers(self) -> list[dict]:
        return (await self.async_get_options()).get("printers", [])

    async def async_save_printers(self, printers: list[dict]) -> None:
        if not self.slug:
            raise RuntimeError("The AirPrint add-on was not found")

        options = await self.async_get_options()
        options["printers"] = printers

        await self._supervisor().set_addon_options(self.slug, AddonsOptions(config=options))
        await self._supervisor().restart_addon(self.slug)
