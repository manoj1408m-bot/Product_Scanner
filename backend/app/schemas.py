from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


# --- Auth & Users ---
class UserRegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=72)
    role: str = Field(default="consumer")
    organization: Optional[str] = None


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    organization: Optional[str] = None
    is_active: bool
    is_demo: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class AdminUserUpdateRequest(BaseModel):
    role: Optional[str] = None
    is_active: Optional[bool] = None


# --- Investigations ---
class InvestigationCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    barcode: Optional[str] = Field(default=None, max_length=64)
    package_shape: str = Field(default="box")
    notes: Optional[str] = None
    category_hint: Optional[str] = None


class DeclarationCorrectionRequest(BaseModel):
    field_key: str
    new_value: str
    reason: Optional[str] = "Manual verification update"


class ClassificationConfirmRequest(BaseModel):
    confirmed_category: str


class BarcodeLookupRequest(BaseModel):
    barcode: str = Field(..., min_length=4, max_length=64)
    barcode_format: Optional[str] = "EAN-13"
    investigation_id: Optional[int] = None


class EcommerceListingRequest(BaseModel):
    investigation_id: int
    platform_name: Optional[str] = None
    listing_url: Optional[str] = None
    product_title: Optional[str] = None
    listed_mrp: Optional[float] = None
    listed_selling_price: Optional[float] = None
    listed_net_quantity: Optional[str] = None
    listed_manufacturer: Optional[str] = None
    listed_country_of_origin: Optional[str] = None
    raw_text: Optional[str] = None


class ReceiptManualRequest(BaseModel):
    investigation_id: int
    retailer_name: Optional[str] = None
    purchase_date: Optional[str] = None
    product_description: Optional[str] = None
    quantity: float = 1.0
    unit_price: Optional[float] = None
    discount: float = 0.0
    tax_amount: float = 0.0
    total_amount: Optional[float] = None
    raw_text: Optional[str] = None


class CrossVerifyRequest(BaseModel):
    investigation_id: int


class ComplianceEvaluateRequest(BaseModel):
    investigation_id: Optional[int] = None
    category: str = "Packaged foods"
    declarations: Dict[str, Any] = Field(default_factory=dict)
    is_imported: bool = False
    net_quantity_grams_or_ml: Optional[float] = None
    is_industrial_or_institutional: bool = False
    rule_version_date: Optional[str] = None
    captured_sides: List[str] = Field(default_factory=list)
    unreadable_fields: List[str] = Field(default_factory=list)


class ComplianceSimulateRequest(BaseModel):
    investigation_id: Optional[int] = None
    category: str = "Packaged foods"
    original_declarations: Dict[str, Any] = Field(default_factory=dict)
    corrected_declarations: Dict[str, Any] = Field(default_factory=dict)
    layout_components: List[Dict[str, Any]] = Field(default_factory=list)
    is_imported: bool = False
    rule_version_date: Optional[str] = None
    save_correction: bool = True
    notes: Optional[str] = None


class ReviewDecisionRequest(BaseModel):
    investigation_id: int
    finding_id: Optional[int] = None
    decision: str  # confirmed_violation, rejected_finding, needs_more_evidence, cleared
    rationale: str = Field(..., min_length=3)


class QuantityVerifyRequest(BaseModel):
    investigation_id: Optional[int] = None
    product_identifier: Optional[str] = None
    declared_net_quantity: float
    declaration_source: Optional[str] = None
    measurement_unit: str = Field(default="g")  # g, kg, ml, L, units, pcs
    measured_gross_weight: Optional[float] = None
    packaging_tare_weight: Optional[float] = None
    measured_net_weight: Optional[float] = None
    measurement_basis: Optional[str] = None  # gravimetric, volumetric, count
    volume_density_g_per_ml: Optional[float] = None
    instrument_details: Optional[str] = None
    measurement_uncertainty: Optional[float] = None


class StressTestRunRequest(BaseModel):
    mutations: List[str] = Field(
        default_factory=lambda: ["missing_mrp", "artificial_blur", "glare_simulation"]
    )
    base_product_name: str = "NutriGrain Classic Biscuits"
    base_category: str = "Packaged foods"


class ReportGenerateRequest(BaseModel):
    investigation_id: int
    report_type: str = "preliminary_automated"


class RuleCreateRequest(BaseModel):
    rule_code: str
    regulation_name: str
    clause_reference: str
    official_source_url: str
    title: str
    description: str
    plain_explanation: str
    applicable_categories: List[str] = Field(default_factory=list)
    required_declarations: List[str] = Field(default_factory=list)
    exemptions: List[str] = Field(default_factory=list)
    severity: str = "high"
    verification_status: str = "unverified"
    effective_date: str = "2024-01-01"
    correction_guidance: str = ""
