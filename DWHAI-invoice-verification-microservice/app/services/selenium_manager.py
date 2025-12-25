"""
Selenium WebDriver manager with proper lifecycle management
"""

import asyncio
from typing import Optional

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.wait import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from app.config.settings import settings
from app.utils.exceptions import SeleniumException
from app.utils.logger import setup_logger

logger = setup_logger(__name__)


class SeleniumManager:
    """
    Manages Selenium WebDriver lifecycle
    Use as async context manager for automatic cleanup
    """

    def __init__(self) -> None:
        self.driver: Optional[webdriver.Chrome] = None
        self._initialized = False

    async def __aenter__(self):
        """Async context manager entry - initialize driver"""
        await self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup driver"""
        await self.cleanup()

    async def initialize(self):
        """Initialize Chrome WebDriver with options"""
        if self._initialized:
            logger.warning("Driver already initialized")
            return

        try:
            logger.info("Initializing Chrome WebDriver...")

            # Configure Chrome options
            chrome_options = Options()
            chrome_options.add_argument("--no-sandbox")
            chrome_options.add_argument("--disable-dev-shm-usage")
            chrome_options.add_argument("--disable-gpu")
            chrome_options.add_argument("--window-size=1920,1080")

            if settings.SELENIUM_HEADLESS:
                chrome_options.add_argument("--headless=new")
                logger.info("Running in headless mode")

            # Optional: Add more options for stability
            chrome_options.add_argument("--disable-blink-features=AutomationControlled")
            chrome_options.add_experimental_option(
                "excludeSwitches", ["enable-automation"]
            )
            chrome_options.add_experimental_option("useAutomationExtension", False)

            # Initialize service
            service = Service(ChromeDriverManager().install())

            # Create driver (run in thread pool since it's blocking)
            loop = asyncio.get_event_loop()
            self.driver = await loop.run_in_executor(
                None, lambda: webdriver.Chrome(service=service, options=chrome_options)
            )

            # Set timeouts
            if self.driver is None:
                raise RuntimeError("WebDriver not initialized")
            self.driver.implicitly_wait(settings.SELENIUM_TIMEOUT)
            self.driver.set_page_load_timeout(settings.PAGE_LOAD_TIMEOUT)

            self._initialized = True
            logger.info("Chrome WebDriver initialized successfully")

        except Exception as e:
            logger.error(f"Failed to initialize WebDriver: {e}", exc_info=True)
            raise SeleniumException(
                "WebDriver initialization failed", details={"error": str(e)}
            )

    async def cleanup(self):
        """Cleanup and quit driver"""
        if self.driver and self._initialized:
            try:
                logger.info("Closing Chrome WebDriver...")
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(None, self.driver.quit)
                logger.info("Chrome WebDriver closed successfully")
            except Exception as e:
                logger.error(f"Error closing WebDriver: {e}")
            finally:
                self.driver = None
                self._initialized = False

    def get_driver(self) -> webdriver.Chrome:
        """
        Get the WebDriver instance

        Returns:
            Chrome WebDriver instance

        Raises:
            SeleniumException: If driver not initialized
        """
        if not self._initialized or not self.driver:
            raise SeleniumException(
                "WebDriver not initialized. Use 'async with SeleniumManager()' or call initialize() first."
            )
        return self.driver

    def get_wait(self, timeout: Optional[int] = None) -> WebDriverWait:
        """
        Get WebDriverWait instance

        Args:
            timeout: Wait timeout in seconds (default from settings)

        Returns:
            WebDriverWait instance
        """
        driver = self.get_driver()
        wait_timeout = timeout or settings.SELENIUM_TIMEOUT
        return WebDriverWait(driver, wait_timeout)

    async def navigate_to(self, url: str):
        """
        Navigate to URL

        Args:
            url: Target URL
        """
        try:
            driver = self.get_driver()
            logger.info(f"Navigating to: {url}")

            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, driver.get, url)

            # Small delay for page to settle
            await asyncio.sleep(1)

        except Exception as e:
            logger.error(f"Navigation failed: {e}")
            raise SeleniumException(
                f"Failed to navigate to {url}", details={"url": url, "error": str(e)}
            )

    async def take_screenshot(self, filename: str) -> bool:
        """
        Take screenshot and save to file

        Args:
            filename: Output filename

        Returns:
            True if successful
        """
        try:
            driver = self.get_driver()
            loop = asyncio.get_event_loop()
            success = await loop.run_in_executor(None, driver.save_screenshot, filename)

            if success:
                logger.info(f"Screenshot saved: {filename}")
            return success

        except Exception as e:
            logger.error(f"Screenshot failed: {e}")
            return False

    async def execute_script(self, script: str):
        """
        Execute JavaScript in browser

        Args:
            script: JavaScript code to execute
        """
        try:
            driver = self.get_driver()
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, driver.execute_script, script)
        except Exception as e:
            logger.error(f"Script execution failed: {e}")
            raise SeleniumException(
                "Failed to execute JavaScript",
                details={"script": script, "error": str(e)},
            )


# Factory function for dependency injection
async def create_selenium_manager() -> SeleniumManager:
    """Create and initialize SeleniumManager instance"""
    manager = SeleniumManager()
    await manager.initialize()
    return manager
