import os
import json
import xmltodict
from utils.config import ATTACH_DIR, load_extraction_prompt, get_model
from pypdf import PdfReader
from utils.rabbitmq import RabbitMQConnection
import logging

logger = logging.getLogger(__name__)

#----------------------------------------Logic trích xuất PDF --------------------------------------------------------    
def _pdf_extraction_logic(file_path: str) -> dict:
    """
    [FIXED] Trả về Dictionary thay vì String để đồng nhất với XML logic
    """
    logger.info(f"[MS2_Extractor]: Running PDF/OCR logic for {file_path}")

    raw_data = None
    instruction = None

    try:
        parsed_invoice = PdfReader(file_path)
        # Đọc tối đa 2 trang đầu để tránh file quá nặng
        raw_data = ""
        for i in range(min(len(parsed_invoice.pages), 2)):
            text = parsed_invoice.pages[i].extract_text()
            if text:
                raw_data += text + "\n"
                
    except Exception as e: 
        logger.error(f"[MS2_Extractor]: Error during parsing PDF: {e}")
        return None

    try:
        instruction = load_extraction_prompt()
    except Exception as e:
        logger.error(f"[MS2_Extractor]: Extraction prompt not found {e}!")
        return None

    if not raw_data or not instruction:
        logger.error("[MS2_Extractor]: Missing raw_data or instruction, aborting.")
        return None

    prompt = f"{instruction}\n  Here's the invoice:\n{raw_data}"
    logger.info("[MS2_Extractor]: Sending prompt to model...")

    try:
        model = get_model()
        if model is None:
            raise ValueError("Model is not loaded")
        
        # Gọi Gemini
        respond = model.generate_content(prompt, generation_config={"temperature": 0.0}).text.strip()
        logger.info("[MS2_Extractor]: Extraction completed.")
        
        # Clean markdown json
        clean_text = respond.strip()
        if clean_text.startswith('```json'):
            clean_text = clean_text[7:]
        if clean_text.endswith('```'):
            clean_text = clean_text[:-3]
        clean_text = clean_text.strip()

        # [FIX] Parse JSON string thành Dict ngay tại đây
        try:
            invoice_dict = json.loads(clean_text)
            return invoice_dict
        except json.JSONDecodeError as e:
            logger.error(f"[MS2_Extractor]: Failed to parse JSON from LLM: {e}")
            # Fallback: trả về raw text bọc trong dict để debug
            return {"error": "json_parse_error", "raw_response": clean_text}

    except Exception as e:
        logger.error(f"Error during extraction model execution: {e}")
        return None

import glob

def _find_attachment_files(email_id: str, extension: str) -> list:
    """
    Tìm tất cả attachment files cho một email_id theo pattern mới.
    Hỗ trợ cả format cũ và format mới:
    - Format cũ: {email_id}.xml
    - Format mới: {email_id}_{index}_{filename}.xml
    
    Returns: List of file paths
    """
    files = []
    
    # Tìm theo pattern mới: {email_id}_{index}_{filename}.{ext}
    new_pattern = os.path.join(ATTACH_DIR, f"{email_id}_*.{extension}")
    files.extend(glob.glob(new_pattern))
    
    # Fallback: tìm theo pattern cũ cho backward compatibility
    old_pattern = os.path.join(ATTACH_DIR, f"{email_id}.{extension}")
    if os.path.exists(old_pattern) and old_pattern not in files:
        files.append(old_pattern)
    
    # Sort để đảm bảo thứ tự nhất quán (index 0, 1, 2...)
    files.sort()
    return files

def _load_xml_content(email_id: str):
    """
    Tải nội dung file XML đính kèm từ ATTACH_DIR.
    Trả về nội dung của file XML đầu tiên tìm được.
    """
    try:
        xml_files = _find_attachment_files(email_id, "xml")
        if xml_files:
            # Lấy file đầu tiên
            file_path = xml_files[0]
            logger.info(f"[MS2_Extractor]: Loading XML from {file_path}")
            with open(file_path, "rb") as f:
                file_content = f.read().strip()
                if not file_content:
                    return None
                return file_content.decode("utf-8-sig")
        return None
    except Exception as e:
        logger.error(f"[MS2_Extractor]: Error loading XML: {e}")
        return None

def _load_all_xml_contents(email_id: str) -> list:
    """
    Tải nội dung TẤT CẢ các file XML đính kèm từ ATTACH_DIR.
    Returns: List of tuples (file_path, xml_content)
    """
    results = []
    try:
        xml_files = _find_attachment_files(email_id, "xml")
        for file_path in xml_files:
            try:
                with open(file_path, "rb") as f:
                    file_content = f.read().strip()
                    if file_content:
                        content = file_content.decode("utf-8-sig")
                        results.append((file_path, content))
                        logger.info(f"[MS2_Extractor]: Loaded XML from {file_path}")
            except Exception as e:
                logger.error(f"[MS2_Extractor]: Error reading {file_path}: {e}")
                continue
    except Exception as e:
        logger.error(f"[MS2_Extractor]: Error finding XML files: {e}")
    return results

def map_invoice(file_content: str) -> dict:
    """
    Parse XML and extract structured data matching InvoiceDB schema
    """
    try:
        data = xmltodict.parse(file_content)
        hdon = data.get("HDon", {})
        dl = hdon.get("DLHDon", {})
        ndhd = dl.get("NDHDon", {})
        ttchung = dl.get("TTChung", {})
        nban = ndhd.get("NBan", {})
        nmua = ndhd.get("NMua", {})
        ttoan = ndhd.get("TToan", {})
        
        dshhdvu = ndhd.get("DSHHDVu", {}).get("HHDVu", [])
        if isinstance(dshhdvu, dict): 
            dshhdvu = [dshhdvu]

        # Extract VAT rate summary from THTTLTSuat
        # Format: {"8.0": 305096.0, "10.0": 150000.0} (vat_rate: vat_amount)
        vat_rate_summary = {}
        thtt_ltsuat = ttoan.get("THTTLTSuat", {})
        ltsuat_list = thtt_ltsuat.get("LTSuat", [])
        if isinstance(ltsuat_list, dict):
            ltsuat_list = [ltsuat_list]
        
        for ltsuat in ltsuat_list:
            vat_rate_str = str(ltsuat.get("TSuat", "0%")).replace('%', '').replace(',', '').strip()
            vat_amount = float(str(ltsuat.get("TThue", 0) or 0).replace('%', '').replace(',', ''))
            if vat_rate_str:
                vat_rate_summary[vat_rate_str] = vat_amount

        extractedInvoice = {
            "invoice_type": ttchung.get("THDon", ""),
            "vendor_tax_code": nban.get("MST", ""),
            "vendor_name": nban.get("Ten", ""),
            "vendor_address": nban.get("DChi", ""),
            "buyer_tax_code": nmua.get("MST", ""),
            "buyer_name": nmua.get("Ten", ""),
            "buyer_address": nmua.get("DChi", ""),
            "invoice_number": ttchung.get("SHDon", ""),
            "template_code": ttchung.get("KHMSHDon", ""),
            "invoice_series": ttchung.get("KHHDon", ""),
            "issued_date": ttchung.get("NLap", ""),
            "currency_code": ttchung.get("DVTTe", "VND"),
            "total_amount_before_vat": float(str(ttoan.get("TgTCThue", 0) or 0).replace('%', '').replace(',', '')),
            "total_vat_amount": float(str(ttoan.get("TgTThue", 0) or 0).replace('%', '').replace(',', '')),
            "total_amount_after_vat": float(str(ttoan.get("TgTTTBSo", 0) or 0).replace('%', '').replace(',', '')),
            "vat_rate_summary": vat_rate_summary,
            "items": []
        }
        
        # Loop through items and add to invoice
        for idx, item in enumerate(dshhdvu):
            # Extract product_code from MHHDVu field
            product_code = item.get("MHHDVu", "")
            
            # Extract promotion_flag from TChat field
            # TChat=1 means normal item, TChat=2 means promotional/free item
            tchat = str(item.get("TChat", "1"))
            promotion_flag = (tchat == "2")
            
            # Extract complex fields from TTKhac for VAT and Total Amount
            vat_amount = 0.0
            amount_after_vat = 0.0
            
            tt_khac = item.get("TTKhac", {})
            if tt_khac:
                tt_in_list = tt_khac.get("TTin", [])
                if isinstance(tt_in_list, dict):
                    tt_in_list = [tt_in_list]
                
                for ttin in tt_in_list:
                    ttruong = ttin.get("TTruong", "")
                    dlieu = ttin.get("DLieu")
                    
                    # Extract vat_amount from "Tiền thuế" section
                    if ttruong == "Tiền thuế" and dlieu and not isinstance(dlieu, dict):
                        try:
                            vat_amount = float(str(dlieu).replace('%', '').replace(',', ''))
                        except:
                            pass
                    
                    # Extract from "TTMR" section which contains both TThue and TTST
                    if ttruong == "TTMR" and isinstance(dlieu, dict):
                        try:
                            if "TTST" in dlieu:
                                amount_after_vat = float(str(dlieu["TTST"]).replace('%', '').replace(',', ''))
                            if "TThue" in dlieu and vat_amount == 0:
                                vat_amount = float(str(dlieu["TThue"]).replace('%', '').replace(',', ''))
                        except:
                            pass
            
            amount_before_vat = float(str(item.get("ThTien", 0) or 0).replace('%', '').replace(',', ''))
            
            # Fallback calculation if amount_after_vat is still 0
            if amount_after_vat == 0:
                amount_after_vat = amount_before_vat + vat_amount

            # Extract quantity and convert to integer
            quantity_raw = float(str(item.get("SLuong", 0) or 0).replace('%', '').replace(',', ''))
            quantity = int(quantity_raw) if quantity_raw == int(quantity_raw) else quantity_raw
            
            # Extract line_number from STT field or use index
            line_number = item.get("STT", idx + 1)
            if isinstance(line_number, str):
                try:
                    line_number = int(line_number)
                except:
                    line_number = idx + 1

            extractedInvoice["items"].append({
                "line_number": line_number,
                "product_code": product_code,
                "product_name": item.get("THHDVu", ""),
                "unit_name": item.get("DVTinh", ""),
                "quantity": quantity,
                "unit_price": float(str(item.get("DGia", 0) or 0).replace('%', '').replace(',', '')),
                "amount_before_vat": amount_before_vat,
                "vat_rate": float(str(item.get("TSuat", 0) or 0).replace('%', '').replace(',', '')),
                "vat_amount": vat_amount,
                "amount_after_vat": amount_after_vat,
                "promotion_flag": promotion_flag
            })
        
        return extractedInvoice
    except Exception as e:
        logger.error(f"[xmlMap]: Error mapping XML: {e}")
        return None

#------------------------------------------------------------------------------------------------------------------------------

def publish_invoice_data(invoice_data: dict, rabbitmq_conn=None):
    """
    Serializes and publishes invoice data to RabbitMQ.
    [FIXED] Sử dụng đúng Routing Key từ main.py
    [OPTIONAL] Chấp nhận rabbitmq_conn từ bên ngoài để tái sử dụng
    """
    if not invoice_data:
        logger.error("[MS2_Publisher]: No invoice data to publish.")
        return

    should_close = False
    rmq = rabbitmq_conn

    try:
        if rmq is None:
            logger.error("[MS2_Publisher]: Initializing new RabbitMQ connection...")
            rmq = RabbitMQConnection()
            rmq.connect()
            should_close = True

        message_body = json.dumps(invoice_data, ensure_ascii=False)
        
        # [FIX QUAN TRỌNG] Routing key phải khớp với binding trong main.py
        # Exchange: invoice_exchange -> Routing Key: invoice.to.persistence -> Queue: queue.for_persistence
        target_routing_key = 'invoice.to.persistence'
        
        logger.info(f"[MS2_Publisher]: Publishing to '{target_routing_key}'...")
        rmq.publish(
            exchange='invoice_exchange',
            routing_key=target_routing_key,
            body=message_body
        )
        logger.info("[MS2_Publisher]: Message published successfully.")

    except Exception as e:
        logger.error(f"[MS2_Publisher]: Failed to publish message to RabbitMQ: {e}")
        raise
    finally:
        if should_close and rmq:
            rmq.close()


def extract_invoice_data(email_id: str, email_metadata=None, rabbitmq_conn=None):
    """
    Hàm điều phối trích xuất chung.
    Xử lý TẤT CẢ các invoice attachments trong email và publish từng cái.
    Có thể nhận rabbitmq_conn từ worker để tối ưu hiệu năng.
    
    Returns: List of extracted invoice data hoặc None nếu không có invoice nào
    """
    if not isinstance(email_id, str) or not email_id:
        logger.error(f"[MS2_Extractor]: Invalid email_id: {email_id}")
        return None
    
    logger.info(f"[MS2_Extractor]: Processing {email_id}...")
    all_extracted_data = []
    
    # 1. Tìm và xử lý TẤT CẢ các file XML
    xml_contents = _load_all_xml_contents(email_id)
    if xml_contents:
        logger.info(f"[MS2_Extractor]: Found {len(xml_contents)} XML file(s) for {email_id}")
        for file_path, xml_content in xml_contents:
            try:
                extracted_data = map_invoice(xml_content)
                if extracted_data:
                    extracted_data['_source_file'] = file_path
                    all_extracted_data.append(extracted_data)
                    logger.info(f"[MS2_Extractor]: Successfully extracted invoice from {file_path}")
            except Exception as e:
                logger.error(f"[MS2_Extractor]: Error extracting from {file_path}: {e}")
                continue
    
    # 2. Tìm và xử lý TẤT CẢ các file PDF nếu không có XML hoặc cần thêm
    pdf_files = _find_attachment_files(email_id, "pdf")
    if pdf_files:
        logger.info(f"[MS2_Extractor]: Found {len(pdf_files)} PDF file(s) for {email_id}")
        for pdf_path in pdf_files:
            try:
                extracted_data = _pdf_extraction_logic(pdf_path)
                if extracted_data:
                    extracted_data['_source_file'] = pdf_path
                    all_extracted_data.append(extracted_data)
                    logger.info(f"[MS2_Extractor]: Successfully extracted invoice from {pdf_path}")
            except Exception as e:
                logger.error(f"[MS2_Extractor]: Error extracting from {pdf_path}: {e}")
                continue
    
    if not all_extracted_data:
        logger.error(f"[MS2_Extractor]: No valid attachments found for {email_id}")
        return None
    
    logger.info(f"[MS2_Extractor]: Total {len(all_extracted_data)} invoice(s) extracted from {email_id}")
    
    # 3. Publish từng invoice
    published_count = 0
    for idx, extracted_data in enumerate(all_extracted_data):
        # Thêm email_id vào metadata để tiện tracking
        extracted_data['email_id'] = email_id
        
        # Lấy source file path từ extraction và xóa field tạm
        source_file = extracted_data.pop('_source_file', None)
        
        # Merge email metadata if available to satisfy MS2 requirements
        if email_metadata:
            extracted_data['sender'] = email_metadata.get('sender')
            extracted_data['subject'] = email_metadata.get('subject')
            extracted_data['received_at'] = email_metadata.get('received_date')
            extracted_data['outlook_url'] = email_metadata.get('outlook_email_link')
            
            # Set attachments_link to the source file
            extracted_data['attachments_link'] = source_file
        
        # Publish với connection được truyền vào (nếu có)
        try:
            publish_invoice_data(extracted_data, rabbitmq_conn)
            published_count += 1
            logger.info(f"[MS2_Extractor]: Published invoice {idx + 1}/{len(all_extracted_data)} from {email_id}")
        except Exception as e:
            logger.error(f"[MS2_Extractor]: Failed to publish invoice {idx + 1}: {e}")
            continue
    
    if published_count == 0:
        logger.error(f"[MS2_Extractor]: Failed to publish any invoices for {email_id}")
        return None
    
    logger.info(f"[MS2_Extractor]: ✅ Successfully published {published_count}/{len(all_extracted_data)} invoice(s) from {email_id}")
    return all_extracted_data
