from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False, index=True)  # consumer, inspector, manufacturer, admin
    description = Column(String(255), nullable=False)
    permissions = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    users = relationship("User", back_populates="role")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(120), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id"), nullable=False)
    organization = Column(String(200), nullable=True)
    is_active = Column(Boolean, default=True)
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    role = relationship("Role", back_populates="users")
    investigations = relationship("Investigation", back_populates="user")
    audit_logs = relationship("AuditLog", back_populates="user")
    notifications = relationship("Notification", back_populates="user")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    barcode = Column(String(64), unique=True, nullable=True, index=True)
    name = Column(String(255), nullable=False, index=True)
    brand = Column(String(150), nullable=True)
    category = Column(String(100), nullable=False, default="Other packaged goods", index=True)
    manufacturer_name = Column(String(255), nullable=True)
    country_of_origin = Column(String(100), nullable=True)
    package_shape = Column(String(50), default="box")  # box, bottle, can, pouch, packet
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    variants = relationship("ProductVariant", back_populates="product", cascade="all, delete-orphan")
    batches = relationship("ProductBatch", back_populates="product", cascade="all, delete-orphan")
    investigations = relationship("Investigation", back_populates="product")
    fingerprints = relationship("DigitalFingerprint", back_populates="product", cascade="all, delete-orphan")


class ProductKnowledgeEntry(Base):
    """Self-expanding verified Product Knowledge Base (separating general product data from batch-specific dates/MRP)."""
    __tablename__ = "product_knowledge_entries"

    id = Column(Integer, primary_key=True, index=True)
    barcode = Column(String(64), unique=True, nullable=False, index=True)
    gtin_14 = Column(String(14), nullable=True, index=True)
    barcode_format = Column(String(30), default="EAN-13")
    product_name = Column(String(255), nullable=False, index=True)
    brand = Column(String(150), nullable=True, index=True)
    category = Column(String(120), nullable=False, default="Unclassified")
    subcategory = Column(String(120), nullable=True)
    variant = Column(String(150), nullable=True)
    package_type = Column(String(80), nullable=True)
    net_quantity = Column(String(80), nullable=True)
    unit_of_measurement = Column(String(30), nullable=True)
    reference_mrp = Column(Float, nullable=True)
    pricing_source = Column(String(150), nullable=True)
    price_record_date = Column(String(40), nullable=True)
    manufacturer_name = Column(String(255), nullable=True)
    manufacturer_address = Column(Text, nullable=True)
    packer_details = Column(Text, nullable=True)
    importer_details = Column(Text, nullable=True)
    country_of_origin = Column(String(100), nullable=True)
    consumer_care_number = Column(String(64), nullable=True)
    consumer_care_email = Column(String(120), nullable=True)
    official_website = Column(String(255), nullable=True)
    ingredients_text = Column(Text, nullable=True)
    nutriments = Column(JSON, default=dict)
    allergens = Column(Text, nullable=True)
    veg_non_veg = Column(String(40), nullable=True)
    fssai_license = Column(String(64), nullable=True)
    image_front_url = Column(String(500), nullable=True)
    image_ingredients_url = Column(String(500), nullable=True)
    image_nutrition_url = Column(String(500), nullable=True)
    sources = Column(JSON, default=list)
    verification_status = Column(String(50), default="user_verified")  # database_verified, manufacturer_provided, previously_verified, user_verified
    is_manufacturer_catalog = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ProductVariant(Base):
    __tablename__ = "product_variants"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    variant_name = Column(String(150), nullable=False)
    net_quantity_value = Column(Float, nullable=True)
    net_quantity_unit = Column(String(30), nullable=True)
    declared_mrp = Column(Float, nullable=True)
    mrp_currency = Column(String(10), default="INR")
    created_at = Column(DateTime(timezone=True), default=utcnow)

    product = relationship("Product", back_populates="variants")


class ProductBatch(Base):
    __tablename__ = "product_batches"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_number = Column(String(100), nullable=False, index=True)
    manufacturing_date = Column(String(64), nullable=True)
    expiry_date = Column(String(64), nullable=True)
    declared_mrp = Column(Float, nullable=True)
    declared_net_quantity = Column(String(64), nullable=True)
    manufacturer_address = Column(Text, nullable=True)
    observations_count = Column(Integer, default=1)
    anomaly_flags = Column(JSON, default=list)
    first_seen_at = Column(DateTime(timezone=True), default=utcnow)
    last_seen_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    product = relationship("Product", back_populates="batches")


class Investigation(Base):
    __tablename__ = "investigations"

    id = Column(Integer, primary_key=True, index=True)
    investigation_code = Column(String(40), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    barcode = Column(String(64), nullable=True, index=True)
    package_shape = Column(String(50), default="box")
    status = Column(String(50), default="created", index=True)  # created, collecting_evidence, analyzing, review_pending, completed
    agent_stage = Column(String(50), default="OBSERVE")  # OBSERVE, ANALYZE, REQUEST_EVIDENCE, CROSS_VERIFY, EVALUATE, REVIEW, COMPLETE
    agent_guidance = Column(JSON, default=list)
    overall_status = Column(String(64), default="pending")  # passed_evaluated_checks, potential_violation, missing_evidence, manual_review_required, inspector_confirmed_violation
    declaration_coverage = Column(Float, default=0.0)
    average_ocr_confidence = Column(Float, default=0.0)
    processing_time_ms = Column(Float, default=0.0)
    is_demo = Column(Boolean, default=False, index=True)
    demo_scenario = Column(String(64), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="investigations")
    product = relationship("Product", back_populates="investigations")
    images = relationship("InspectionImage", back_populates="investigation", cascade="all, delete-orphan")
    ocr_results = relationship("OCRResult", back_populates="investigation", cascade="all, delete-orphan")
    declarations = relationship("ExtractedDeclaration", back_populates="investigation", cascade="all, delete-orphan")
    classifications = relationship("ProductClassification", back_populates="investigation", cascade="all, delete-orphan")
    barcode_lookups = relationship("BarcodeLookupResult", back_populates="investigation", cascade="all, delete-orphan")
    ecommerce_evidences = relationship("EcommerceEvidence", back_populates="investigation", cascade="all, delete-orphan")
    receipts = relationship("PurchaseReceipt", back_populates="investigation", cascade="all, delete-orphan")
    evidence_records = relationship("EvidenceRecord", back_populates="investigation", cascade="all, delete-orphan")
    findings = relationship("ComplianceFinding", back_populates="investigation", cascade="all, delete-orphan")
    forensics = relationship("ForensicFinding", back_populates="investigation", cascade="all, delete-orphan")
    corrections = relationship("PackagingCorrection", back_populates="investigation", cascade="all, delete-orphan")
    quantity_measurements = relationship("QuantityMeasurement", back_populates="investigation", cascade="all, delete-orphan")
    reports = relationship("GeneratedReport", back_populates="investigation", cascade="all, delete-orphan")
    reviews = relationship("ReviewDecision", back_populates="investigation", cascade="all, delete-orphan")


class InspectionImage(Base):
    __tablename__ = "inspection_images"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    side = Column(String(30), default="front")  # front, back, left, right, top, bottom, receipt, listing
    file_path = Column(String(500), nullable=False)
    original_filename = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    quality_score = Column(Float, default=0.0)
    quality_metrics = Column(JSON, default=dict)  # blur, brightness, contrast, glare, readability, warnings
    is_readable = Column(Boolean, default=True)
    perceptual_hash = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="images")
    ocr_results = relationship("OCRResult", back_populates="image", cascade="all, delete-orphan")


class OCRResult(Base):
    __tablename__ = "ocr_results"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(Integer, ForeignKey("inspection_images.id", ondelete="CASCADE"), nullable=True, index=True)
    engine = Column(String(50), default="rapidocr-ppocr")
    language = Column(String(30), default="en")
    raw_text = Column(Text, default="")
    regions = Column(JSON, default=list)  # [{text, confidence, bbox}]
    average_confidence = Column(Float, default=0.0)
    processing_time_ms = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="ocr_results")
    image = relationship("InspectionImage", back_populates="ocr_results")


class ExtractedDeclaration(Base):
    __tablename__ = "extracted_declarations"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    field_key = Column(String(80), nullable=False, index=True)
    field_label = Column(String(120), nullable=False)
    extracted_value = Column(Text, nullable=True)
    original_ocr_value = Column(Text, nullable=True)
    confidence = Column(Float, default=0.0)
    source_side = Column(String(30), default="front")
    bbox = Column(JSON, nullable=True)
    is_manually_corrected = Column(Boolean, default=False)
    corrected_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    audit_history = Column(JSON, default=list)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    investigation = relationship("Investigation", back_populates="declarations")


class ProductClassification(Base):
    __tablename__ = "product_classifications"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    predicted_category = Column(String(120), nullable=False)
    confidence = Column(Float, default=0.0)
    alternative_categories = Column(JSON, default=list)
    supporting_evidence = Column(JSON, default=list)
    method = Column(String(80), default="hybrid-text-metadata-cv")
    manually_confirmed = Column(Boolean, default=False)
    confirmed_category = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="classifications")


class BarcodeLookupResult(Base):
    __tablename__ = "barcode_lookup_results"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=True, index=True)
    barcode = Column(String(64), nullable=False, index=True)
    barcode_format = Column(String(30), default="EAN-13")
    source_name = Column(String(100), nullable=False)  # Open Food Facts, Open Beauty Facts, Simulated Demo, Unavailable
    is_available = Column(Boolean, default=False)
    is_simulated = Column(Boolean, default=False)
    product_name = Column(String(255), nullable=True)
    brand = Column(String(150), nullable=True)
    category = Column(String(150), nullable=True)
    quantity = Column(String(100), nullable=True)
    ingredients_text = Column(Text, nullable=True)
    country_of_origin = Column(String(100), nullable=True)
    raw_payload = Column(JSON, default=dict)
    fetched_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="barcode_lookups")


class EcommerceEvidence(Base):
    __tablename__ = "ecommerce_evidence"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    platform_name = Column(String(120), nullable=True)
    listing_url = Column(String(1000), nullable=True)
    product_title = Column(String(255), nullable=True)
    listed_mrp = Column(Float, nullable=True)
    listed_selling_price = Column(Float, nullable=True)
    listed_net_quantity = Column(String(80), nullable=True)
    listed_manufacturer = Column(String(255), nullable=True)
    listed_country_of_origin = Column(String(100), nullable=True)
    source_type = Column(String(50), default="manual_entry")  # manual_entry, url_fetch, image_ocr, simulated_demo
    raw_text = Column(Text, nullable=True)
    confidence = Column(Float, default=0.8)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="ecommerce_evidences")


class PurchaseReceipt(Base):
    __tablename__ = "purchase_receipts"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    retailer_name = Column(String(200), nullable=True)
    purchase_date = Column(String(64), nullable=True)
    product_description = Column(String(255), nullable=True)
    quantity = Column(Float, default=1.0)
    unit_price = Column(Float, nullable=True)
    discount = Column(Float, default=0.0)
    tax_amount = Column(Float, default=0.0)
    total_amount = Column(Float, nullable=True)
    raw_ocr_text = Column(Text, nullable=True)
    redacted_fields = Column(JSON, default=list)
    confidence = Column(Float, default=0.75)
    image_path = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="receipts")


class EvidenceRecord(Base):
    __tablename__ = "evidence_records"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    source_layer = Column(String(40), nullable=False)  # physical_label, barcode_db, ecommerce, receipt
    field_name = Column(String(100), nullable=False)
    normalized_value = Column(Text, nullable=True)
    raw_value = Column(Text, nullable=True)
    confidence = Column(Float, default=0.0)
    is_available = Column(Boolean, default=True)
    is_simulated = Column(Boolean, default=False)
    recorded_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="evidence_records")


class LegalRule(Base):
    __tablename__ = "legal_rules"

    id = Column(Integer, primary_key=True, index=True)
    rule_code = Column(String(80), unique=True, nullable=False, index=True)
    government_authority = Column(String(200), nullable=False, default="Department of Consumer Affairs")
    regulation_name = Column(String(255), nullable=False)
    clause_reference = Column(String(150), nullable=False)
    official_document_ref = Column(String(255), nullable=True)
    official_source_url = Column(String(500), nullable=False)
    source_document_hash = Column(String(64), nullable=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    plain_explanation = Column(Text, nullable=False)
    applicable_categories = Column(JSON, default=list)
    package_characteristics = Column(JSON, default=dict)
    required_declarations = Column(JSON, default=list)
    required_evidence = Column(JSON, default=list)
    exemptions = Column(JSON, default=list)
    amendment_history = Column(JSON, default=list)
    publication_date = Column(String(30), nullable=True)
    effective_date = Column(String(30), nullable=True)
    superseded_date = Column(String(30), nullable=True)
    last_verification_date = Column(String(30), nullable=True)
    human_review_status = Column(String(40), default="approved")  # approved, pending_review, quarantined, rejected
    severity = Column(String(30), default="high")  # critical, high, medium, low
    verification_status = Column(String(30), default="verified")  # verified, unverified
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    versions = relationship("LegalRuleVersion", back_populates="rule", cascade="all, delete-orphan")


class LegalRuleVersion(Base):
    __tablename__ = "legal_rule_versions"
    __table_args__ = (UniqueConstraint("rule_id", "version", name="uq_rule_version"),)

    id = Column(Integer, primary_key=True, index=True)
    rule_id = Column(Integer, ForeignKey("legal_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(String(30), nullable=False)
    official_document_ref = Column(String(255), nullable=True)
    publication_date = Column(String(30), nullable=True)
    effective_date = Column(String(30), nullable=False, index=True)
    amendment_date = Column(String(30), nullable=True)
    expiration_date = Column(String(30), nullable=True)
    superseded_date = Column(String(30), nullable=True)
    source_document_hash = Column(String(64), nullable=True)
    human_review_status = Column(String(40), default="approved")  # approved, pending_review, quarantined, rejected
    previous_requirement = Column(Text, nullable=True)
    updated_requirement = Column(Text, nullable=False)
    validation_conditions = Column(JSON, default=dict)
    correction_guidance = Column(Text, nullable=False)
    status_label = Column(String(40), default="effective")  # effective, historical, superseded, published_not_yet_effective, draft, future
    created_at = Column(DateTime(timezone=True), default=utcnow)

    rule = relationship("LegalRule", back_populates="versions")


class ComplianceFinding(Base):
    __tablename__ = "compliance_findings"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id = Column(Integer, ForeignKey("legal_rules.id"), nullable=True)
    rule_code = Column(String(80), nullable=False)
    rule_version = Column(String(30), default="2024.1")
    government_authority = Column(String(200), nullable=True)
    regulation_name = Column(String(255), nullable=True)
    official_source_url = Column(String(500), nullable=True)
    official_document_ref = Column(String(255), nullable=True)
    what_was_checked = Column(String(255), nullable=False)
    extracted_value = Column(Text, nullable=True)
    expected_requirement = Column(Text, nullable=False)
    legal_reference = Column(String(255), nullable=False)
    supporting_evidence = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, index=True)  # passed, potential_violation, missing_evidence, unreadable_information, not_applicable, manual_review_required, measurement_required, inspector_confirmed_violation
    severity = Column(String(30), default="medium")
    ocr_confidence = Column(Float, default=0.0)
    evidence_image_side = Column(String(30), nullable=True)
    explanation = Column(Text, nullable=False)
    suggested_correction = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="findings")

    @property
    def compliance_status(self) -> str:
        mapping = {
            "passed": "PASS",
            "potential_violation": "FAIL",
            "missing_evidence": "NEEDS VERIFICATION",
            "unreadable_information": "NEEDS VERIFICATION",
            "manual_review_required": "NEEDS VERIFICATION",
            "not_applicable": "NOT APPLICABLE",
            "not_evaluated": "NOT EVALUATED",
            "measurement_required": "NOT EVALUATED",
        }
        return mapping.get(self.status, "NEEDS VERIFICATION")

    @compliance_status.setter
    def compliance_status(self, _value: str) -> None:
        pass

    @property
    def status_display(self) -> str:
        mapping = {
            "passed": "Pass",
            "potential_violation": "Potential Non-Compliance",
            "missing_evidence": "Needs Verification",
            "unreadable_information": "Needs Verification",
            "manual_review_required": "Human Review Required",
            "not_applicable": "Not Applicable",
            "not_evaluated": "Measurement Required",
            "measurement_required": "Measurement Required",
        }
        return mapping.get(self.status, "Needs Verification")

    @status_display.setter
    def status_display(self, _value: str) -> None:
        pass


class ForensicFinding(Base):
    __tablename__ = "forensic_findings"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(Integer, ForeignKey("inspection_images.id", ondelete="SET NULL"), nullable=True)
    indicator_type = Column(String(100), nullable=False)  # overlapping_sticker, altered_text_ela, glare_obstruction, irregular_alignment, label_damage
    description = Column(Text, nullable=False)
    bbox = Column(JSON, nullable=True)  # [x, y, w, h]
    confidence = Column(Float, default=0.0)
    metrics = Column(JSON, default=dict)
    recommended_next_step = Column(Text, nullable=False)
    verification_status = Column(String(40), default="potential_finding")
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="forensics")


class DigitalFingerprint(Base):
    __tablename__ = "digital_fingerprints"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="SET NULL"), nullable=True)
    fingerprint_hash = Column(String(128), nullable=False, index=True)
    barcode = Column(String(64), nullable=True)
    batch_number = Column(String(100), nullable=True)
    perceptual_hash = Column(String(64), nullable=True)
    snapshot_fields = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    product = relationship("Product", back_populates="fingerprints")


class PackagingCorrection(Base):
    __tablename__ = "packaging_corrections"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    original_declarations = Column(JSON, default=dict)
    corrected_declarations = Column(JSON, default=dict)
    layout_components = Column(JSON, default=list)
    coverage_before = Column(Float, default=0.0)
    coverage_after = Column(Float, default=0.0)
    remaining_issues_count = Column(Integer, default=0)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="corrections")


class QuantityMeasurement(Base):
    __tablename__ = "quantity_measurements"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=True, index=True)
    product_identifier = Column(String(64), nullable=True, index=True)
    declared_net_quantity = Column(Float, nullable=False)
    declaration_source = Column(String(200), nullable=True)
    measurement_unit = Column(String(20), nullable=False)  # g, kg, ml, L, units, pcs
    measured_gross_weight = Column(Float, nullable=True)
    packaging_tare_weight = Column(Float, nullable=True)
    measured_net_weight = Column(Float, nullable=False)
    volume_density_g_per_ml = Column(Float, nullable=True)
    absolute_difference = Column(Float, nullable=False)
    quantity_shortage = Column(Float, nullable=True)
    percentage_difference = Column(Float, nullable=False)
    applicable_tolerance = Column(Float, nullable=True)
    is_within_tolerance = Column(Boolean, nullable=True)
    evaluation_status = Column(String(64), nullable=True)
    applicable_rule = Column(String(255), nullable=True)
    measurement_evidence = Column(Text, nullable=True)
    evaluation_payload = Column(JSON, default=dict)
    instrument_details = Column(String(255), nullable=True)
    measurement_uncertainty = Column(Float, nullable=True)
    disclaimer = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="quantity_measurements")


class GeneratedReport(Base):
    __tablename__ = "generated_reports"

    id = Column(Integer, primary_key=True, index=True)
    report_code = Column(String(64), unique=True, nullable=False, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    generated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    report_type = Column(String(40), default="preliminary_automated")  # preliminary_automated, inspector_reviewed
    file_path = Column(String(500), nullable=False)
    sha256_checksum = Column(String(64), nullable=False, index=True)
    rule_versions_used = Column(JSON, default=list)
    verification_token = Column(String(64), unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="reports")


class ReviewDecision(Base):
    __tablename__ = "review_decisions"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    finding_id = Column(Integer, ForeignKey("compliance_findings.id", ondelete="SET NULL"), nullable=True)
    reviewer_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    decision = Column(String(40), nullable=False)  # confirmed_violation, rejected_finding, needs_more_evidence, cleared
    rationale = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    investigation = relationship("Investigation", back_populates="reviews")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    severity = Column(String(30), default="info")
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    user = relationship("User", back_populates="notifications")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(120), nullable=False, index=True)
    resource_type = Column(String(80), nullable=False)
    resource_id = Column(String(80), nullable=True)
    details = Column(JSON, default=dict)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    user = relationship("User", back_populates="audit_logs")


class StressTestCase(Base):
    __tablename__ = "stress_test_cases"

    id = Column(Integer, primary_key=True, index=True)
    case_code = Column(String(64), unique=True, nullable=False)
    name = Column(String(200), nullable=False)
    scenario_flags = Column(JSON, default=list)
    ground_truth_fields = Column(JSON, default=dict)
    expected_violation_codes = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class StressTestResult(Base):
    __tablename__ = "stress_test_results"

    id = Column(Integer, primary_key=True, index=True)
    run_code = Column(String(64), nullable=False, index=True)
    case_id = Column(Integer, ForeignKey("stress_test_cases.id", ondelete="SET NULL"), nullable=True)
    selected_mutations = Column(JSON, default=list)
    synthetic_image_path = Column(String(500), nullable=True)
    ocr_cer = Column(Float, default=0.0)
    field_precision = Column(Float, default=0.0)
    field_recall = Column(Float, default=0.0)
    classification_correct = Column(Boolean, default=False)
    violation_precision = Column(Float, default=0.0)
    violation_recall = Column(Float, default=0.0)
    false_positive_rate = Column(Float, default=0.0)
    false_negative_rate = Column(Float, default=0.0)
    processing_time_ms = Column(Float, default=0.0)
    ground_truth = Column(JSON, default=dict)
    detected_output = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ScanJob(Base):
    __tablename__ = "scan_jobs"

    id = Column(Integer, primary_key=True, index=True)
    scan_id = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(32), default="queued", nullable=False, index=True)  # queued, processing, completed, failed, cancelled
    current_stage = Column(String(64), default="uploaded", nullable=False)
    current_stage_label = Column(String(160), default="Image uploaded", nullable=False)
    progress_pct = Column(Integer, default=12, nullable=False)
    stage_history = Column(JSON, default=list)

    mode = Column(String(20), default="smart", nullable=False)
    language = Column(String(16), default="en", nullable=False)
    side = Column(String(24), default="front", nullable=False)
    barcode_hint = Column(String(128), nullable=True)
    category_hint = Column(String(120), nullable=True)

    original_filename = Column(String(255), nullable=True)
    original_image_path = Column(String(500), nullable=False)
    original_image_url = Column(String(500), nullable=False)
    enhanced_image_url = Column(String(500), nullable=True)

    detected_barcode = Column(String(64), nullable=True)
    product_name = Column(String(300), nullable=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="SET NULL"), nullable=True)

    result_payload = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    cancel_requested = Column(Boolean, default=False, nullable=False)
    client_request_key = Column(String(128), nullable=True, index=True)

    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class RegulatorySourceDocument(Base):
    """Stores authentic official government source references & SHA-256 integrity hashes."""
    __tablename__ = "regulatory_source_documents"

    id = Column(Integer, primary_key=True, index=True)
    doc_code = Column(String(80), unique=True, nullable=False, index=True)
    government_authority = Column(String(200), nullable=False)
    title = Column(String(255), nullable=False)
    official_document_ref = Column(String(255), nullable=False)
    source_url = Column(String(500), nullable=False)
    publication_date = Column(String(30), nullable=True)
    effective_date = Column(String(30), nullable=True)
    content_excerpt = Column(Text, nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    check_status = Column(String(50), default="verified_seed")  # verified_seed, unchanged, updated_pending_review, unreachable
    created_at = Column(DateTime(timezone=True), default=utcnow)


class RegulatoryUpdateAlert(Base):
    """Stores detected updates from government portals awaiting authorized human review before activation."""
    __tablename__ = "regulatory_update_alerts"

    id = Column(Integer, primary_key=True, index=True)
    source_doc_code = Column(String(80), nullable=False, index=True)
    government_authority = Column(String(200), nullable=False)
    source_url = Column(String(500), nullable=False)
    detected_title = Column(String(255), nullable=False)
    detected_summary = Column(Text, nullable=False)
    previous_hash = Column(String(64), nullable=True)
    detected_hash = Column(String(64), nullable=True)
    review_status = Column(String(40), default="pending_review", index=True)  # pending_review, approved, rejected
    reviewed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    review_notes = Column(Text, nullable=True)
    proposed_rule_payload = Column(JSON, default=dict)
    detected_at = Column(DateTime(timezone=True), default=utcnow)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)


class LicenseVerificationRecord(Base):
    """Tracks official portal/API verification state for FSSAI, BIS CRS, and CDSCO numbers."""
    __tablename__ = "license_verification_records"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True)
    authority = Column(String(120), nullable=False)  # FSSAI, BIS, CDSCO
    license_type = Column(String(120), nullable=False)  # FSSAI License No., BIS CRS R-Number, CDSCO Cosmetic RC
    detected_number = Column(String(120), nullable=True)
    format_valid = Column(Boolean, default=False)
    portal_name = Column(String(200), nullable=False)
    portal_url = Column(String(500), nullable=False)
    verification_status = Column(String(64), default="detected_unverified")  # detected_unverified, manually_verified_portal, verification_failed, unavailable_api
    evidence_notes = Column(Text, nullable=True)
    verified_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

