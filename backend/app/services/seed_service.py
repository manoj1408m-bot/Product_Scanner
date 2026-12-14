import hashlib
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    BarcodeLookupResult,
    ComplianceFinding,
    DigitalFingerprint,
    EcommerceEvidence,
    ExtractedDeclaration,
    ForensicFinding,
    InspectionImage,
    Investigation,
    LegalRule,
    LegalRuleVersion,
    OCRResult,
    Product,
    ProductBatch,
    ProductClassification,
    PurchaseReceipt,
    RegulatorySourceDocument,
    Role,
    User,
)
from app.security import hash_password
from app.services.image_quality import compute_perceptual_hash, evaluate_image_quality
from app.services.rule_engine import evaluate_compliance
from app.services.rules_seed import VERIFIED_RULES_DATA, VERIFIED_SOURCE_DOCUMENTS

settings = get_settings()


def _render_demo_label(path: Path, title: str, lines: list[str], bg=(248, 250, 252), accent=(14, 165, 233), badge: str = "DEMO"):
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 900, 560
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)
    try:
        f_lg = ImageFont.truetype("arial.ttf", 26)
        f_md = ImageFont.truetype("arial.ttf", 19)
        f_sm = ImageFont.truetype("arial.ttf", 15)
    except Exception:
        f_lg = f_md = f_sm = ImageFont.load_default()

    draw.rectangle([16, 16, w - 16, h - 16], outline=(30, 41, 59), width=3)
    draw.rectangle([16, 16, w - 16, 72], fill=(15, 23, 42))
    draw.text((34, 30), title, fill=(248, 250, 252), font=f_lg)
    draw.rectangle([w - 170, 26, w - 28, 60], fill=accent)
    draw.text((w - 158, 34), badge, fill=(15, 23, 42), font=f_sm)

    y = 96
    for ln in lines:
        draw.text((36, y), ln, fill=(15, 23, 42), font=f_md)
        y += 42

    img.save(path, format="PNG")
    return w, h, path.stat().st_size


def seed_database(db: Session) -> None:
    # 1. Roles
    role_defs = {
        "consumer": ("Consumer Mode", ["scan", "check_declarations", "upload_receipt", "view_own_history", "complaint_draft"]),
        "inspector": ("Inspector Mode", ["scan", "inspect", "review_findings", "confirm_violation", "batch_intelligence", "generate_official_report"]),
        "manufacturer": ("Manufacturer Mode", ["upload_label", "repair_studio", "simulate_compliance", "download_guidance"]),
        "admin": ("Admin Mode", ["manage_users", "manage_rules", "view_analytics", "audit_logs", "system_settings"]),
    }
    roles = {}
    for rname, (desc, perms) in role_defs.items():
        r = db.query(Role).filter(Role.name == rname).first()
        if not r:
            r = Role(name=rname, description=desc, permissions=perms)
            db.add(r)
            db.flush()
        roles[rname] = r

    # 2. Demo Users (clearly flagged is_demo=True)
    demo_users = [
        ("consumer.demo@niyam360.in", "Aarav Sharma (Demo Consumer)", "Demo@1234", "consumer", "Public Consumer Portal"),
        ("inspector.demo@niyam360.in", "Priya Nair (Demo Inspector)", "Demo@1234", "inspector", "Legal Metrology Demo Division"),
        ("manufacturer.demo@niyam360.in", "Vikram Mehta (Demo Manufacturer)", "Demo@1234", "manufacturer", "NutriGrain Foods Demo Unit"),
        ("admin.demo@niyam360.in", "System Admin (Demo)", "Demo@1234", "admin", "NIYAM 360 Sandbox"),
    ]
    users_by_email = {}
    for email, name, pwd, rname, org in demo_users:
        u = db.query(User).filter(User.email == email).first()
        if not u:
            u = User(
                email=email,
                full_name=name,
                hashed_password=hash_password(pwd),
                role_id=roles[rname].id,
                organization=org,
                is_active=True,
                is_demo=True,
            )
            db.add(u)
            db.flush()
        users_by_email[email] = u

    # 2b. Verified Official Source Documents (SHA-256 hash integrity)
    for ddata in VERIFIED_SOURCE_DOCUMENTS:
        sdoc = db.query(RegulatorySourceDocument).filter(RegulatorySourceDocument.doc_code == ddata["doc_code"]).first()
        if not sdoc:
            db.add(RegulatorySourceDocument(**ddata))
        else:
            for k in ("government_authority", "title", "official_document_ref", "source_url", "publication_date", "effective_date", "content_excerpt", "sha256_hash"):
                setattr(sdoc, k, ddata[k])

    # 3. Audited Version-Controlled Legal Rules (upsert metadata & versions cleanly on startup)
    for rdata in VERIFIED_RULES_DATA:
        rule = db.query(LegalRule).filter(LegalRule.rule_code == rdata["rule_code"]).first()
        if not rule:
            rule = LegalRule(
                rule_code=rdata["rule_code"],
                government_authority=rdata.get("government_authority", "Department of Consumer Affairs"),
                regulation_name=rdata["regulation_name"],
                clause_reference=rdata["clause_reference"],
                official_document_ref=rdata.get("official_document_ref"),
                official_source_url=rdata["official_source_url"],
                source_document_hash=rdata.get("source_document_hash"),
                title=rdata["title"],
                description=rdata["description"],
                plain_explanation=rdata["plain_explanation"],
                applicable_categories=rdata["applicable_categories"],
                package_characteristics=rdata["package_characteristics"],
                required_declarations=rdata["required_declarations"],
                required_evidence=rdata.get("required_evidence", []),
                exemptions=rdata["exemptions"],
                amendment_history=rdata.get("amendment_history", []),
                publication_date=rdata.get("publication_date"),
                effective_date=rdata.get("effective_date"),
                superseded_date=rdata.get("superseded_date"),
                last_verification_date=rdata.get("last_verification_date"),
                human_review_status=rdata.get("human_review_status", "approved"),
                severity=rdata["severity"],
                verification_status=rdata["verification_status"],
                is_active=True,
            )
            db.add(rule)
            db.flush()
        else:
            for field in (
                "government_authority", "regulation_name", "clause_reference", "official_document_ref",
                "official_source_url", "source_document_hash", "title", "description", "plain_explanation",
                "applicable_categories", "package_characteristics", "required_declarations", "required_evidence",
                "exemptions", "amendment_history", "publication_date", "effective_date", "superseded_date",
                "last_verification_date", "human_review_status", "severity", "verification_status",
            ):
                setattr(rule, field, rdata.get(field))

        existing_versions = {v.version: v for v in rule.versions}
        for v in rdata["versions"]:
            ev = existing_versions.get(v["version"])
            if not ev:
                db.add(LegalRuleVersion(
                    rule_id=rule.id,
                    version=v["version"],
                    official_document_ref=v.get("official_document_ref"),
                    publication_date=v.get("publication_date"),
                    effective_date=v.get("effective_date"),
                    amendment_date=v.get("amendment_date"),
                    superseded_date=v.get("superseded_date"),
                    source_document_hash=v.get("source_document_hash"),
                    human_review_status=v.get("human_review_status", "approved"),
                    previous_requirement=v.get("previous_requirement"),
                    updated_requirement=v["updated_requirement"],
                    validation_conditions=v["validation_conditions"],
                    correction_guidance=v["correction_guidance"],
                    status_label=v["status_label"],
                ))
            else:
                for vf in (
                    "official_document_ref", "publication_date", "effective_date", "amendment_date",
                    "superseded_date", "source_document_hash", "human_review_status",
                    "previous_requirement", "updated_requirement", "validation_conditions",
                    "correction_guidance", "status_label",
                ):
                    setattr(ev, vf, v.get(vf))
    db.commit()

    # 4. Seed 3 Hackathon Demonstration Scenarios (if not already present)
    if db.query(Investigation).filter(Investigation.is_demo == True).count() > 0:  # noqa: E712
        return

    inspector_user = users_by_email["inspector.demo@niyam360.in"]

    # --- Products & Batch History ---
    p1 = Product(
        barcode="8901058851236",
        name="NutriGrain Classic Digestive Biscuits",
        brand="NutriGrain India",
        category="Packaged foods",
        manufacturer_name="NutriGrain Foods Pvt. Ltd.",
        country_of_origin="India",
        package_shape="packet",
    )
    p2 = Product(
        barcode="8901491101837",
        name="Himalayan Glow Botanical Face Serum",
        brand="VedaPure",
        category="Cosmetics",
        manufacturer_name="VedaPure Botanics",
        country_of_origin="India",
        package_shape="bottle",
    )
    p3 = Product(
        barcode="8906010501235",
        name="VoltSync Fast Charge USB-C Braided Cable",
        brand="VoltSync",
        category="Imported commodities",
        manufacturer_name="VoltSync Imports Pvt. Ltd.",
        country_of_origin="Vietnam",
        package_shape="box",
    )
    db.add_all([p1, p2, p3])
    db.flush()

    # Historical batches for Batch Evolution Intelligence
    db.add_all([
        ProductBatch(
            product_id=p1.id,
            batch_number="NG2511A",
            manufacturing_date="11/2025",
            expiry_date="11/2026",
            declared_mrp=45.0,
            declared_net_quantity="200 g",
            manufacturer_address="Plot 42, MIDC Pune, Maharashtra - 411019",
            observations_count=3,
            anomaly_flags=[],
        ),
        ProductBatch(
            product_id=p1.id,
            batch_number="NG2608B",
            manufacturing_date="08/2026",
            expiry_date="08/2027",
            declared_mrp=50.0,
            declared_net_quantity="200 g",
            manufacturer_address="Plot 42, MIDC Pune, Maharashtra - 411019",
            observations_count=2,
            anomaly_flags=["MRP increased from ₹45 to ₹50 (+11.1%) across batch transition"],
        ),
        ProductBatch(
            product_id=p2.id,
            batch_number="VP2604C",
            manufacturing_date="04/2026",
            expiry_date="04/2028",
            declared_mrp=None,
            declared_net_quantity="30 ml",
            manufacturer_address="Missing on observed label",
            observations_count=2,
            anomaly_flags=["Missing mandatory MRP and Consumer Care declarations on batch VP2604C"],
        ),
    ])

    # --- Scenario 1: Product Passing Evaluated Checks ---
    inv1 = Investigation(
        investigation_code="DEMO-INV-001",
        user_id=inspector_user.id,
        product_id=p1.id,
        title="[DEMO] Scenario 1: NutriGrain Classic Digestive Biscuits (Passing)",
        barcode="8901058851236",
        package_shape="packet",
        status="completed",
        agent_stage="COMPLETE",
        is_demo=True,
        demo_scenario="scenario_1_passing",
        processing_time_ms=412.5,
        average_ocr_confidence=0.94,
    )
    db.add(inv1)
    db.flush()

    s1_front_path = settings.upload_path / "demo_s1_front.png"
    s1_back_path = settings.upload_path / "demo_s1_back.png"
    w1, h1, sz1 = _render_demo_label(
        s1_front_path,
        "NutriGrain Classic Digestive Biscuits",
        [
            "Brand: NutriGrain India",
            "Common Name: Digestive Biscuits",
            "Net Qty: 200 g",
            "Barcode: 8901058851234",
            "High Fiber Whole Wheat",
        ],
        accent=(34, 197, 94),
        badge="SYNTHETIC DEMO",
    )
    w2, h2, sz2 = _render_demo_label(
        s1_back_path,
        "NutriGrain Rear Declarations",
        [
            "MRP: Rs. 50.00 (Incl. of all taxes)   USP: Rs. 0.25/g",
            "Mfd: 08/2026   Best Before: 08/2027   Batch No: NG2608B",
            "Manufactured by: NutriGrain Foods Pvt. Ltd., Plot 42, MIDC Pune, Maharashtra - 411019",
            "Customer Care: 1800-123-4567 | care@nutrigrain.example",
            "Ingredients: Whole Wheat Flour (62%), Edible Vegetable Oil, Sugar, Malt Extract",
            "FSSAI Lic. No: 10012022000123 | Country of Origin: India",
        ],
        accent=(34, 197, 94),
        badge="SYNTHETIC DEMO",
    )

    for side, fpath, w, h, sz in [("front", s1_front_path, w1, h1, sz1), ("back", s1_back_path, w2, h2, sz2)]:
        qm = evaluate_image_quality(str(fpath))
        db.add(InspectionImage(
            investigation_id=inv1.id,
            side=side,
            file_path=str(fpath),
            original_filename=fpath.name,
            mime_type="image/png",
            file_size_bytes=sz,
            width=w,
            height=h,
            quality_score=qm["quality_score"],
            quality_metrics=qm,
            is_readable=True,
            perceptual_hash=compute_perceptual_hash(str(fpath)),
        ))

    s1_decls = {
        "product_name": ("Product Name", "Digestive Biscuits", 0.96, "front"),
        "brand_name": ("Brand Name", "NutriGrain India", 0.95, "front"),
        "net_quantity": ("Net Quantity", "200 g", 0.97, "front"),
        "unit_of_measurement": ("Unit of Measurement", "g", 0.97, "front"),
        "mrp": ("Maximum Retail Price (MRP)", "₹50.00", 0.96, "back"),
        "unit_sale_price": ("Unit Sale Price (USP)", "₹0.25/g", 0.93, "back"),
        "manufacturing_date": ("Manufacturing Date", "08/2026", 0.94, "back"),
        "expiry_date": ("Expiry / Best-Before Date", "08/2027", 0.94, "back"),
        "batch_number": ("Batch Number", "NG2608B", 0.92, "back"),
        "manufacturer_name": ("Manufacturer Name", "NutriGrain Foods Pvt. Ltd.", 0.95, "back"),
        "manufacturer_address": ("Manufacturer Address", "Plot 42, MIDC Pune, Maharashtra - 411019", 0.91, "back"),
        "consumer_care_number": ("Consumer Care Number", "1800-123-4567", 0.94, "back"),
        "consumer_care_email": ("Consumer Care Email", "care@nutrigrain.example", 0.93, "back"),
        "ingredients": ("Ingredients", "Whole Wheat Flour (62%), Edible Vegetable Oil, Sugar, Malt Extract", 0.90, "back"),
        "license_number": ("FSSAI License", "10012022000123", 0.95, "back"),
        "country_of_origin": ("Country of Origin", "India", 0.95, "back"),
    }
    s1_flat = {}
    s1_confs = {}
    for fk, (lbl, val, conf, side) in s1_decls.items():
        s1_flat[fk] = val
        s1_confs[fk] = conf
        db.add(ExtractedDeclaration(
            investigation_id=inv1.id,
            field_key=fk,
            field_label=lbl,
            extracted_value=val,
            original_ocr_value=val,
            confidence=conf,
            source_side=side,
        ))
    db.add(ProductClassification(
        investigation_id=inv1.id,
        predicted_category="Packaged foods",
        confidence=0.94,
        alternative_categories=[{"category": "Beverages", "score": 0.12}],
        supporting_evidence=["Matched Packaged foods keywords: biscuit, wheat, fssai", "Barcode database suggests Packaged foods"],
        manually_confirmed=True,
        confirmed_category="Packaged foods",
    ))
    db.add(BarcodeLookupResult(
        investigation_id=inv1.id,
        barcode="8901058851236",
        barcode_format="EAN-13",
        source_name="Simulated Demonstration Catalog",
        is_available=True,
        is_simulated=True,
        product_name="NutriGrain Classic Digestive Biscuits",
        brand="NutriGrain India",
        category="Packaged foods",
        quantity="200 g",
        country_of_origin="India",
        raw_payload={"demo_mrp": 50.0},
    ))
    eval1 = evaluate_compliance(db, "Packaged foods", s1_flat, s1_confs, captured_sides=["front", "back"])
    inv1.overall_status = eval1["overall_status"]
    inv1.declaration_coverage = eval1["declaration_coverage"]
    for f in eval1["findings"]:
        db.add(ComplianceFinding(investigation_id=inv1.id, **f))

    # --- Scenario 2: Potentially Non-Compliant Product ---
    inv2 = Investigation(
        investigation_code="DEMO-INV-002",
        user_id=inspector_user.id,
        product_id=p2.id,
        title="[DEMO] Scenario 2: VedaPure Face Serum (Missing Mandatory Declarations)",
        barcode="8901491101837",
        package_shape="bottle",
        status="review_pending",
        agent_stage="REVIEW",
        is_demo=True,
        demo_scenario="scenario_2_non_compliant",
        processing_time_ms=528.0,
        average_ocr_confidence=0.87,
    )
    db.add(inv2)
    db.flush()

    s2_front = settings.upload_path / "demo_s2_front.png"
    s2_back = settings.upload_path / "demo_s2_back.png"
    w1, h1, sz1 = _render_demo_label(
        s2_front,
        "VedaPure Himalayan Glow Face Serum",
        [
            "Brand: VedaPure",
            "Net Vol: 30 ml",
            "Botanical Vitamin C + Niacinamide",
        ],
        accent=(245, 158, 11),
        badge="SYNTHETIC DEMO",
    )
    w2, h2, sz2 = _render_demo_label(
        s2_back,
        "VedaPure Rear Label (Incomplete)",
        [
            "Batch No: VP2604C   Mfd: 04/2026",
            "Ingredients: Aqua, Niacinamide, Aloe Leaf Extract, Glycerin",
            "Manufactured by: VedaPure Botanics",
            "[MRP, Consumer Care & Expiry Date Missing on Sample Label]",
        ],
        accent=(239, 68, 68),
        badge="SYNTHETIC DEMO",
    )
    for side, fpath, w, h, sz in [("front", s2_front, w1, h1, sz1), ("back", s2_back, w2, h2, sz2)]:
        qm = evaluate_image_quality(str(fpath))
        db.add(InspectionImage(
            investigation_id=inv2.id,
            side=side,
            file_path=str(fpath),
            original_filename=fpath.name,
            mime_type="image/png",
            file_size_bytes=sz,
            width=w,
            height=h,
            quality_score=qm["quality_score"],
            quality_metrics=qm,
            is_readable=True,
            perceptual_hash=compute_perceptual_hash(str(fpath)),
        ))

    s2_decls = {
        "product_name": ("Product Name", "Himalayan Glow Face Serum", 0.91, "front"),
        "brand_name": ("Brand Name", "VedaPure", 0.92, "front"),
        "net_quantity": ("Net Quantity", "30 ml", 0.93, "front"),
        "unit_of_measurement": ("Unit of Measurement", "ml", 0.93, "front"),
        "batch_number": ("Batch Number", "VP2604C", 0.89, "back"),
        "manufacturing_date": ("Manufacturing Date", "04/2026", 0.88, "back"),
        "manufacturer_name": ("Manufacturer Name", "VedaPure Botanics", 0.87, "back"),
        "ingredients": ("Ingredients", "Aqua, Niacinamide, Aloe Leaf Extract, Glycerin", 0.86, "back"),
    }
    s2_flat = {}
    s2_confs = {}
    for fk, (lbl, val, conf, side) in s2_decls.items():
        s2_flat[fk] = val
        s2_confs[fk] = conf
        db.add(ExtractedDeclaration(
            investigation_id=inv2.id,
            field_key=fk,
            field_label=lbl,
            extracted_value=val,
            original_ocr_value=val,
            confidence=conf,
            source_side=side,
        ))
    db.add(ProductClassification(
        investigation_id=inv2.id,
        predicted_category="Cosmetics",
        confidence=0.91,
        alternative_categories=[{"category": "Personal care", "score": 0.42}],
        supporting_evidence=["Matched Cosmetics keywords: serum, niacinamide, aqua, glycerin"],
        manually_confirmed=True,
        confirmed_category="Cosmetics",
    ))
    db.add(BarcodeLookupResult(
        investigation_id=inv2.id,
        barcode="8901491101837",
        barcode_format="EAN-13",
        source_name="Simulated Demonstration Catalog",
        is_available=True,
        is_simulated=True,
        product_name="Himalayan Glow Botanical Face Serum",
        brand="VedaPure",
        category="Cosmetics",
        quantity="30 ml",
        country_of_origin="India",
        raw_payload={"demo_mrp": 399.0},
    ))
    db.add(ForensicFinding(
        investigation_id=inv2.id,
        indicator_type="irregular_printing",
        description="Missing price block region detected below Batch No.; verify whether MRP sticker detached prior to sale.",
        bbox=[0.04, 0.55, 0.85, 0.14],
        confidence=0.67,
        metrics={"missing_region_hint": True},
        recommended_next_step="Inspect physical bottle carton for detached or missing MRP panel.",
        verification_status="potential_finding",
    ))
    eval2 = evaluate_compliance(db, "Cosmetics", s2_flat, s2_confs, captured_sides=["front", "back"])
    inv2.overall_status = eval2["overall_status"]
    inv2.declaration_coverage = eval2["declaration_coverage"]
    for f in eval2["findings"]:
        db.add(ComplianceFinding(investigation_id=inv2.id, **f))

    # --- Scenario 3: Quad-Layer Investigation (Listing Mismatch + Receipt Overcharging) ---
    inv3 = Investigation(
        investigation_code="DEMO-INV-003",
        user_id=inspector_user.id,
        product_id=p3.id,
        title="[DEMO] Scenario 3: VoltSync USB-C Cable (Quad-Layer Discrepancy & Overcharging)",
        barcode="8906010501235",
        package_shape="box",
        status="review_pending",
        agent_stage="REVIEW",
        is_demo=True,
        demo_scenario="scenario_3_quad_layer",
        processing_time_ms=640.2,
        average_ocr_confidence=0.89,
    )
    db.add(inv3)
    db.flush()

    s3_front = settings.upload_path / "demo_s3_front.png"
    s3_back = settings.upload_path / "demo_s3_back.png"
    w1, h1, sz1 = _render_demo_label(
        s3_front,
        "VoltSync USB-C Braided Cable (1.5m)",
        [
            "Brand: VoltSync",
            "Common Name: USB-C Data & Charging Cable",
            "Net Qty: 1 unit",
            "Barcode: 8906010501239",
        ],
        accent=(56, 189, 248),
        badge="SYNTHETIC DEMO",
    )
    w2, h2, sz2 = _render_demo_label(
        s3_back,
        "VoltSync Importer & Price Panel",
        [
            "MRP: Rs. 499.00 (Incl. of all taxes)   USP: Rs. 499/unit",
            "Imported by: VoltSync Imports Pvt. Ltd., Sector 18, Gurugram - 122001",
            "Month & Year of Import: 07/2026",
            "Country of Origin: Vietnam",
            "Customer Care: 1800-889-2211 | support@voltsync.example",
        ],
        accent=(56, 189, 248),
        badge="SYNTHETIC DEMO",
    )
    for side, fpath, w, h, sz in [("front", s3_front, w1, h1, sz1), ("back", s3_back, w2, h2, sz2)]:
        qm = evaluate_image_quality(str(fpath))
        db.add(InspectionImage(
            investigation_id=inv3.id,
            side=side,
            file_path=str(fpath),
            original_filename=fpath.name,
            mime_type="image/png",
            file_size_bytes=sz,
            width=w,
            height=h,
            quality_score=qm["quality_score"],
            quality_metrics=qm,
            is_readable=True,
            perceptual_hash=compute_perceptual_hash(str(fpath)),
        ))

    s3_decls = {
        "product_name": ("Product Name", "USB-C Data & Charging Cable", 0.92, "front"),
        "brand_name": ("Brand Name", "VoltSync", 0.93, "front"),
        "net_quantity": ("Net Quantity", "1 unit", 0.94, "front"),
        "unit_of_measurement": ("Unit of Measurement", "unit", 0.94, "front"),
        "mrp": ("Maximum Retail Price (MRP)", "₹499.00", 0.95, "back"),
        "importer_details": ("Importer Details", "VoltSync Imports Pvt. Ltd., Sector 18, Gurugram - 122001", 0.90, "back"),
        "import_date": ("Import Date", "07/2026", 0.89, "back"),
        "country_of_origin": ("Country of Origin", "Vietnam", 0.93, "back"),
        "consumer_care_number": ("Consumer Care Number", "1800-889-2211", 0.91, "back"),
        "consumer_care_email": ("Consumer Care Email", "support@voltsync.example", 0.90, "back"),
    }
    s3_flat = {}
    s3_confs = {}
    for fk, (lbl, val, conf, side) in s3_decls.items():
        s3_flat[fk] = val
        s3_confs[fk] = conf
        db.add(ExtractedDeclaration(
            investigation_id=inv3.id,
            field_key=fk,
            field_label=lbl,
            extracted_value=val,
            original_ocr_value=val,
            confidence=conf,
            source_side=side,
        ))
    db.add(ProductClassification(
        investigation_id=inv3.id,
        predicted_category="Imported commodities",
        confidence=0.89,
        alternative_categories=[{"category": "Electronic accessories", "score": 0.78}],
        supporting_evidence=["Importer details and non-India origin ('Vietnam') detected"],
        manually_confirmed=True,
        confirmed_category="Imported commodities",
    ))
    db.add(BarcodeLookupResult(
        investigation_id=inv3.id,
        barcode="8906010501235",
        barcode_format="EAN-13",
        source_name="Simulated Demonstration Catalog",
        is_available=True,
        is_simulated=True,
        product_name="VoltSync Fast Charge USB-C Braided Cable",
        brand="VoltSync",
        category="Imported commodities",
        quantity="1 unit",
        country_of_origin="Vietnam",
        raw_payload={"demo_mrp": 499.0},
    ))
    db.add(EcommerceEvidence(
        investigation_id=inv3.id,
        platform_name="Simulated Marketplace Listing",
        listing_url="https://marketplace.example/voltsync-usbc-cable",
        product_title="VoltSync Fast Charge USB-C Braided Cable (2 Pack)",
        listed_mrp=599.0,
        listed_selling_price=549.0,
        listed_net_quantity="2 units",
        listed_manufacturer="VoltSync Imports Pvt. Ltd.",
        listed_country_of_origin="China",
        source_type="simulated_demo",
        confidence=0.90,
    ))
    db.add(PurchaseReceipt(
        investigation_id=inv3.id,
        retailer_name="Metro Gadget Hub (Demo Receipt)",
        purchase_date="2026-12-01",
        product_description="VoltSync USB-C Cable 1U",
        quantity=1.0,
        unit_price=580.0,
        discount=0.0,
        tax_amount=88.47,
        total_amount=580.0,
        raw_ocr_text="Metro Gadget Hub\n01/12/2026\nVoltSync USB-C Cable 1U x1  580.00\nTotal: Rs 580.00",
        redacted_fields=["phone_number"],
        confidence=0.91,
    ))
    eval3 = evaluate_compliance(db, "Imported commodities", s3_flat, s3_confs, is_imported=True, captured_sides=["front", "back"])
    inv3.overall_status = "potential_violation"
    inv3.declaration_coverage = eval3["declaration_coverage"]
    for f in eval3["findings"]:
        db.add(ComplianceFinding(investigation_id=inv3.id, **f))

    # Digital fingerprints
    for inv, prod, batch_no in [(inv1, p1, "NG2608B"), (inv2, p2, "VP2604C"), (inv3, p3, "VS2607")]:
        fp_raw = f"{prod.barcode}|{prod.name}|{batch_no}"
        db.add(DigitalFingerprint(
            product_id=prod.id,
            investigation_id=inv.id,
            fingerprint_hash=hashlib.sha256(fp_raw.encode()).hexdigest()[:32],
            barcode=prod.barcode,
            batch_number=batch_no,
            perceptual_hash="a4b2c8d1e0f31234",
            snapshot_fields={"category": prod.category, "manufacturer": prod.manufacturer_name},
        ))

    db.commit()
