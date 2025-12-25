# app/services/business_checker.py

"""
Service for checking business/vendor status on GDT website
"""

import asyncio
from datetime import datetime
from typing import Dict, Optional

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

from app.config.settings import settings
from app.services.captcha_solver import CaptchaSolverService
from app.services.selenium_manager import SeleniumManager
from app.utils.exceptions import BusinessStatusCheckException
from app.utils.logger import setup_logger

logger = setup_logger(__name__)


class BusinessStatusService:
    """Handles business/vendor status checking on GDT website"""

    def __init__(
        self, selenium_manager: SeleniumManager, captcha_solver: CaptchaSolverService
    ):
        self.selenium_manager = selenium_manager
        self.captcha_solver = captcha_solver
        self.gdt_url = settings.GDT_BUSINESS_URL

    async def check_business_status(self, vendor_tax_code: str) -> Dict:
        """
        Check business/vendor status on GDT website

        Args:
            vendor_tax_code: Vendor tax code to check

        Returns:
            Dictionary with business status information
        """
        start_time = datetime.utcnow()

        try:
            logger.info(
                f"Starting business status check for: {vendor_tax_code}",
                extra={"vendor_tax_code": vendor_tax_code},
            )

            driver = self.selenium_manager.get_driver()
            wait = self.selenium_manager.get_wait(timeout=15)

            # Navigate to business lookup page
            await self.selenium_manager.navigate_to(self.gdt_url)
            await asyncio.sleep(2)

            # Enter tax code
            logger.info("Entering tax code...")
            tax_code_input = wait.until(
                EC.presence_of_element_located((By.NAME, "mst"))
            )
            tax_code_input.clear()
            tax_code_input.send_keys(vendor_tax_code)

            # Handle captcha
            captcha_code = await self._solve_captcha_on_page(driver, wait)

            if not captcha_code:
                raise BusinessStatusCheckException(
                    "Failed to solve captcha",
                    details={"vendor_tax_code": vendor_tax_code},
                )

            # Enter captcha
            captcha_input = wait.until(
                EC.presence_of_element_located((By.ID, "captcha"))
            )
            captcha_input.clear()
            captcha_input.send_keys(captcha_code)

            # Submit form
            search_button = driver.find_element(
                By.XPATH, "//input[@type='button' and @class='subBtn']"
            )
            search_button.click()
            logger.info("Form submitted")

            await asyncio.sleep(3)

            # Parse result
            result = await self._parse_business_status(driver, wait, vendor_tax_code)

            # Calculate processing time
            duration = (datetime.utcnow() - start_time).total_seconds()
            result["processing_time_seconds"] = duration

            logger.info(
                f"Business status check completed: {result['status_text']}",
                extra={
                    "vendor_tax_code": vendor_tax_code,
                    "is_active": result["is_active"],
                    "duration_ms": duration * 1000,
                },
            )

            return result

        except Exception as e:
            logger.error(
                f"Business status check failed: {e}",
                extra={"vendor_tax_code": vendor_tax_code},
                exc_info=True,
            )
            raise BusinessStatusCheckException(
                f"Failed to check business status: {str(e)}",
                details={"vendor_tax_code": vendor_tax_code, "error": str(e)},
            )

    async def _solve_captcha_on_page(self, driver, wait) -> Optional[str]:
        """
        Solve captcha from the business lookup page

        Args:
            driver: Selenium WebDriver
            wait: WebDriverWait instance

        Returns:
            Captcha code string
        """
        try:
            logger.info("Solving captcha...")

            captcha_img_element = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, "//img[contains(@src, 'captcha.png')]")
                )
            )

            # Save captcha screenshot
            captcha_filename = f"captcha_business_{datetime.utcnow().timestamp()}.png"
            captcha_img_element.screenshot(captcha_filename)

            # Solve captcha
            captcha_code = await self.captcha_solver.solve_captcha(captcha_filename)

            logger.info(f"Captcha solved: {captcha_code}")
            return captcha_code

        except Exception as e:
            logger.error(f"Failed to solve captcha: {e}")
            return None

    async def _parse_business_status(self, driver, wait, vendor_tax_code: str) -> Dict:
        """
        Parse business status from result table

        Args:
            driver: Selenium WebDriver
            wait: WebDriverWait instance
            vendor_tax_code: Tax code being checked

        Returns:
            Dictionary with business status
        """
        try:
            # Wait for result table
            result_table = wait.until(
                EC.presence_of_element_located((By.CLASS_NAME, "ta_border"))
            )

            rows = result_table.find_elements(By.TAG_NAME, "tr")

            # Skip header row, iterate through data rows
            for row in rows[1:]:
                cols = row.find_elements(By.TAG_NAME, "td")

                if len(cols) < 2:
                    continue

                # Column 1 typically contains tax code
                row_tax_code = cols[1].text.strip()

                if row_tax_code == vendor_tax_code:
                    # Last column typically contains status
                    status_text = cols[-1].text.strip()
                    is_active = "NNT đang hoạt động" in status_text

                    logger.info(
                        f"Found matching tax code with status: {status_text}",
                        extra={
                            "vendor_tax_code": vendor_tax_code,
                            "status_text": status_text,
                            "is_active": is_active,
                        },
                    )

                    return {
                        "vendor_tax_code": vendor_tax_code,
                        "is_active": is_active,
                        "status_text": status_text,
                        "checked_at": datetime.utcnow(),
                    }

            # No matching tax code found
            logger.warning(f"No matching tax code found: {vendor_tax_code}")
            return {
                "vendor_tax_code": vendor_tax_code,
                "is_active": False,
                "status_text": "Không tìm thấy thông tin",
                "checked_at": datetime.utcnow(),
            }

        except Exception as e:
            logger.error(f"Failed to parse business status: {e}")
            return {
                "vendor_tax_code": vendor_tax_code,
                "is_active": False,
                "status_text": f"Error parsing result: {str(e)}",
                "checked_at": datetime.utcnow(),
            }

    async def check_multiple_vendors(self, vendor_tax_codes: list[str]) -> list[Dict]:
        """
        Check status for multiple vendors

        Args:
            vendor_tax_codes: List of tax codes to check

        Returns:
            List of status dictionaries
        """
        results = []

        for tax_code in vendor_tax_codes:
            try:
                result = await self.check_business_status(tax_code)
                results.append(result)

                # Small delay between requests
                await asyncio.sleep(2)

            except Exception as e:
                logger.error(f"Failed to check vendor {tax_code}: {e}")
                results.append(
                    {
                        "vendor_tax_code": tax_code,
                        "is_active": False,
                        "status_text": f"Error: {str(e)}",
                        "checked_at": datetime.utcnow(),
                    }
                )

        return results
