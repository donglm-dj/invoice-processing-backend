# app/services/invoice_verifier.py

"""
Improved invoice verification service with captcha retry logic
"""

import asyncio
from datetime import datetime
from typing import Any, Dict, Optional

from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

from app.config.settings import settings
from app.repositories.repository_invoice import InvoiceRepository
from app.services.captcha_solver import CaptchaSolverService
from app.services.selenium_manager import SeleniumManager
from app.utils.exceptions import VerificationFailedException
from app.utils.logger import setup_logger

logger = setup_logger(__name__)


class InvoiceVerificationService:
    """Handles invoice verification on GDT website with smart captcha retry"""

    def __init__(
        self,
        selenium_manager: SeleniumManager,
        captcha_solver: CaptchaSolverService,
        invoice_repository: InvoiceRepository,
    ):
        self.selenium_manager = selenium_manager
        self.captcha_solver = captcha_solver
        self.invoice_repository = invoice_repository
        self.gdt_url = settings.GDT_INVOICE_URL
        self.max_captcha_attempts = 3  # Max attempts for wrong captcha

    async def verify_invoice(self, invoice_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Verify a single invoice on GDT website with captcha retry
        """
        start_time = datetime.utcnow()

        logger.info(
            "Starting invoice verification",
            extra={
                "vendor_tax_code": invoice_data["vendor_tax_code"],
                "invoice_series": invoice_data["invoice_series"],
                "invoice_number": invoice_data["invoice_number"],
            },
        )

        driver = self.selenium_manager.get_driver()
        wait = self.selenium_manager.get_wait(timeout=20)

        try:
            await self._open_gdt_page()
            await self._close_popup_if_exists(driver, wait)

            last_exception: Optional[Exception] = None

            for attempt in range(1, self.max_captcha_attempts + 1):
                try:
                    result = await self._verify_with_single_attempt(
                        driver=driver,
                        wait=wait,
                        invoice_data=invoice_data,
                        attempt=attempt,
                        start_time=start_time,
                    )
                    return result

                except VerificationFailedException as e:
                    last_exception = e
                    if attempt < self.max_captcha_attempts:
                        logger.warning(
                            f"Attempt {attempt} failed, retrying captcha...",
                            exc_info=e,
                        )
                        await self._refresh_captcha(driver, wait)
                        continue
                    break

            # 🔴 All attempts exhausted
            raise VerificationFailedException(
                "Invoice verification failed after all captcha attempts",
                details={
                    "invoice": invoice_data,
                    "attempts": self.max_captcha_attempts,
                    "last_error": str(last_exception),
                },
            )

        except VerificationFailedException:
            raise

        except Exception as e:
            logger.error(
                "Unexpected invoice verification error",
                extra={
                    "invoice_series": invoice_data.get("invoice_series"),
                    "invoice_number": invoice_data.get("invoice_number"),
                },
                exc_info=True,
            )
            raise VerificationFailedException(
                f"Failed to verify invoice: {str(e)}",
                details={"invoice": invoice_data},
            )

    async def _open_gdt_page(self) -> None:
        await self.selenium_manager.navigate_to(self.gdt_url)
        await asyncio.sleep(2)

    async def _close_popup_if_exists(self, driver, wait) -> None:
        try:
            popup = wait.until(
                EC.presence_of_element_located((By.CLASS_NAME, "ant-modal-content"))
            )
            close_button = driver.find_element(By.CLASS_NAME, "ant-modal-close")
            close_button.click()
            await asyncio.sleep(1)
            logger.info("Popup closed")
        except Exception:
            logger.debug("No popup to close")

    async def _verify_with_single_attempt(
        self,
        driver,
        wait,
        invoice_data: Dict[str, Any],
        attempt: int,
        start_time: datetime,
    ) -> Dict[str, Any]:
        logger.info(f"Captcha attempt {attempt}/{self.max_captcha_attempts}")

        if attempt == 1:
            await self._fill_form_fields(driver, wait, invoice_data)

        captcha_code = await self._solve_captcha_on_page(driver, wait)

        if not captcha_code:
            raise VerificationFailedException("Captcha solving failed")

        captcha_input = wait.until(EC.presence_of_element_located((By.ID, "cvalue")))
        captcha_input.clear()
        captcha_input.send_keys(captcha_code)

        search_button = driver.find_element(
            By.XPATH, "//button[span[text()='Tìm kiếm']]"
        )
        search_button.click()

        await asyncio.sleep(5)

        result = await self._parse_verification_result(driver, wait, invoice_data)

        if self._is_captcha_error(result):
            raise VerificationFailedException(f"Wrong captcha: {captcha_code}")

        # ✅ success
        duration = (datetime.utcnow() - start_time).total_seconds()
        result.update(
            {
                "processing_time_seconds": duration,
                "captcha_attempts": attempt,
            }
        )

        logger.info(
            f"Invoice verification completed: {result['verification_result']}",
            extra={
                "invoice_series": invoice_data["invoice_series"],
                "invoice_number": invoice_data["invoice_number"],
                "duration_ms": duration * 1000,
                "captcha_attempts": attempt,
            },
        )

        return result

    async def _fill_form_fields(self, driver, wait, invoice_data: Dict):
        """Fill all form fields with improved error handling"""
        logger.info("Filling form fields...")

        try:
            # Vendor tax code
            tax_code_input = wait.until(
                EC.presence_of_element_located((By.ID, "nbmst"))
            )
            tax_code_input.clear()
            tax_code_input.send_keys(invoice_data["vendor_tax_code"])
            logger.debug("Tax code filled")

            # Invoice type dropdown - IMPROVED
            dropdown = wait.until(EC.element_to_be_clickable((By.ID, "lhdon")))

            # Scroll into view if needed
            driver.execute_script("arguments[0].scrollIntoView(true);", dropdown)
            await asyncio.sleep(0.3)

            dropdown.click()
            logger.debug("Dropdown clicked")

            # Wait longer for options to appear
            await asyncio.sleep(1.5)

            # Try multiple XPath strategies
            invoice_type = invoice_data["invoice_type"]
            xpath_options = [
                f"//li[./span[text()='{invoice_type}']]",
                f"//li[contains(text(), '{invoice_type}')]",
                f"//li[@title='{invoice_type}']",
                f"//div[contains(@class, 'ant-select-item')]//span[text()='{invoice_type}']",
            ]

            invoice_type_element = None
            for xpath in xpath_options:
                try:
                    invoice_type_element = wait.until(
                        EC.element_to_be_clickable((By.XPATH, xpath))
                    )
                    logger.debug(f"Found invoice type with XPath: {xpath}")
                    break
                except TimeoutException:
                    logger.debug(f"XPath failed: {xpath}")
                    continue

            if not invoice_type_element:
                # Take screenshot for debugging
                screenshot_path = f"debug_dropdown_{datetime.utcnow().timestamp()}.png"
                driver.save_screenshot(screenshot_path)
                logger.error(
                    f"Cannot find invoice type dropdown option. Screenshot: {screenshot_path}"
                )

                # Log available options
                try:
                    options = driver.find_elements(
                        By.XPATH, "//li[contains(@class, 'ant-select-item')]"
                    )
                    available_options = [opt.text for opt in options]
                    logger.error(f"Available options: {available_options}")
                except Exception as e:
                    logger.error(f"Cannot get available options: {e}")

                raise TimeoutException(
                    f"Invoice type '{invoice_type}' not found in dropdown"
                )

            invoice_type_element.click()
            logger.debug("Invoice type selected")
            await asyncio.sleep(0.5)

            # Invoice series
            series_input = wait.until(EC.presence_of_element_located((By.ID, "khhdon")))
            series_input.clear()
            series_input.send_keys(invoice_data["invoice_series"])
            logger.debug("Invoice series filled")

            # Invoice number
            number_input = wait.until(EC.presence_of_element_located((By.ID, "shdon")))
            number_input.clear()
            number_input.send_keys(invoice_data["invoice_number"])
            logger.debug("Invoice number filled")

            # VAT amount
            vat_input = wait.until(EC.presence_of_element_located((By.ID, "tgtthue")))
            vat_input.clear()
            vat_input.send_keys(str(invoice_data["total_vat_amount"]))
            logger.debug("VAT amount filled")

            # Total amount after VAT
            total_input = wait.until(
                EC.presence_of_element_located((By.ID, "tgtttbso"))
            )
            total_input.clear()
            total_input.send_keys(str(invoice_data["total_amount_after_vat"]))
            logger.debug("Total amount filled")

            logger.info("Form filled successfully")

        except TimeoutException as e:
            logger.error(f"Timeout while filling form: {e}")
            # Take screenshot
            screenshot_path = f"debug_form_error_{datetime.utcnow().timestamp()}.png"
            driver.save_screenshot(screenshot_path)
            logger.error(f"Error screenshot saved: {screenshot_path}")
            raise
        except Exception as e:
            logger.error(f"Error filling form: {e}", exc_info=True)
            raise

    async def _solve_captcha_on_page(self, driver, wait) -> Optional[str]:
        """
        Solve captcha from the page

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
                    (By.XPATH, "//div[contains(@class, 'Captcha__ImageWrapper')]//img")
                )
            )

            # Save captcha screenshot
            timestamp = datetime.utcnow().timestamp()
            captcha_filename = f"captcha_{timestamp}.png"
            captcha_img_element.screenshot(captcha_filename)
            logger.info(f"Captcha image saved: {captcha_filename}")

            # Solve captcha
            captcha_code = await self.captcha_solver.solve_captcha(captcha_filename)

            logger.info(f"Captcha solved: {captcha_code}")
            return captcha_code

        except Exception as e:
            logger.error(f"Failed to solve captcha: {e}")
            return None

    async def _refresh_captcha(self, driver, wait):
        """Refresh captcha by clicking reload button or clearing form"""
        try:
            # Try to find and click captcha reload button
            try:
                reload_button = wait.until(
                    EC.element_to_be_clickable(
                        (
                            By.XPATH,
                            "//button[@aria-label='reload' or contains(@class, 'reload')]",
                        )
                    )
                )
                reload_button.click()
                logger.info("Captcha refreshed via reload button")
                await asyncio.sleep(1)
                return
            except Exception:
                logger.warning("Reload button not found")

            # Alternative: Clear captcha input to trigger refresh
            try:
                captcha_input = driver.find_element(By.ID, "cvalue")
                captcha_input.clear()
                # Click somewhere else to trigger potential refresh
                captcha_input.click()
                await asyncio.sleep(0.5)
                logger.info("Captcha input cleared")
                return
            except Exception:
                pass

            # Last resort: Reload entire page
            logger.warning("Reloading entire page to refresh captcha")
            await self.selenium_manager.navigate_to(self.gdt_url)
            await asyncio.sleep(3)

        except Exception as e:
            logger.error(f"Failed to refresh captcha: {e}")

    def _is_captcha_error(self, result: Dict) -> bool:
        """
        Check if the result indicates a captcha error

        Args:
            result: Verification result dictionary

        Returns:
            True if captcha was wrong
        """
        message = result.get("message", "").lower()

        # Common captcha error indicators
        captcha_error_keywords = [
            "mã xác thực",
            "captcha",
            "không đúng",
            "sai",
            "invalid",
            "incorrect",
        ]

        # Check if message is empty (often indicates captcha error)
        if not message or message.strip() == "":
            logger.warning("Empty result message - likely captcha error")
            return True

        # Check for captcha error keywords
        for keyword in captcha_error_keywords:
            if keyword in message:
                logger.warning(f"Captcha error detected: '{keyword}' in message")
                return True

        return False

    async def _parse_verification_result(
        self, driver, wait, invoice_data: Dict
    ) -> Dict:
        """
        Parse verification result from page

        Args:
            driver: Selenium WebDriver
            wait: WebDriverWait instance
            invoice_data: Invoice data

        Returns:
            Dictionary with verification result
        """
        try:
            # Save screenshot for debugging
            screenshot_path = f"debug_result_{datetime.utcnow().timestamp()}.png"
            driver.save_screenshot(screenshot_path)
            logger.info(f"Result screenshot saved: {screenshot_path}")

            result_container = wait.until(
                EC.presence_of_element_located(
                    (
                        By.XPATH,
                        "//section[contains(@class, 'styles__SearchContentBox')]",
                    )
                )
            )

            # Get all text from container
            container_text = result_container.text.strip()
            logger.info(f"Container full text: '{container_text}'")

            # Try to find result message
            result_text = ""
            try:
                result_message = result_container.find_element(By.TAG_NAME, "p")
                result_text = result_message.text.strip()
            except Exception:
                logger.warning("Cannot find <p> tag in result container")
                result_text = container_text

            # Check for error messages
            try:
                error_elements = driver.find_elements(
                    By.XPATH,
                    "//*[contains(text(), 'Mã xác thực') or contains(text(), 'không đúng') or contains(text(), 'sai')]",
                )
                if error_elements:
                    error_text = error_elements[0].text
                    logger.warning(f"Found error message: {error_text}")
                    result_text = error_text
            except Exception:
                pass

            logger.info(f"Verification result text: '{result_text}'")

            # Check if invoice is valid
            is_valid = "Tồn tại hóa đơn có thông tin trùng khớp" in result_text

            if is_valid:
                # Update database
                await self.invoice_repository.mark_invoice_verified(
                    vendor_tax_code=invoice_data["vendor_tax_code"],
                    invoice_series=invoice_data["invoice_series"],
                    invoice_number=invoice_data["invoice_number"],
                    verified_by="system",
                )

                verification_result = "VERIFIED"
                message = "Invoice found and verified on GDT website"
            else:
                # Check if it's captcha error or not found
                if not result_text or self._is_captcha_error({"message": result_text}):
                    verification_result = "CAPTCHA_ERROR"
                else:
                    verification_result = "NOT_FOUND"
                message = result_text or "No result returned from GDT"

            return {
                "success": is_valid,
                "verification_result": verification_result,
                "message": message,
                "vendor_tax_code": invoice_data["vendor_tax_code"],
                "invoice_series": invoice_data["invoice_series"],
                "invoice_number": invoice_data["invoice_number"],
                "verified_at": datetime.utcnow(),
            }

        except Exception as e:
            logger.error(f"Failed to parse verification result: {e}", exc_info=True)
            return {
                "success": False,
                "verification_result": "ERROR",
                "message": f"Failed to parse result: {str(e)}",
                "vendor_tax_code": invoice_data["vendor_tax_code"],
                "invoice_series": invoice_data["invoice_series"],
                "invoice_number": invoice_data["invoice_number"],
                "verified_at": datetime.utcnow(),
            }
