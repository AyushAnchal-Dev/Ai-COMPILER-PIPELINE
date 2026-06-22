from pydantic import BaseModel, Field, field_validator
from typing import List, Dict, Any, Optional

# --- Intent Schema ---
class IntentModel(BaseModel):
    domain: str = Field(..., description="The high-level application domain (e.g. CRM, E-commerce)")
    features: List[str] = Field(..., description="Key features/modules requested (e.g. auth, payments, dashboard)")
    roles: List[str] = Field(..., description="List of user roles (e.g. admin, customer, manager)")
    conflictReport: Optional[str] = Field(None, description="Optional conflict report")

# --- System Design (Intermediate Blueprint) ---
class EntityAttribute(BaseModel):
    name: str
    type: str  # e.g., string, integer, boolean, datetime

class EntityModel(BaseModel):
    name: str
    attributes: List[EntityAttribute]

class RelationshipModel(BaseModel):
    from_entity: str = Field(..., alias="from")
    to_entity: str = Field(..., alias="to")
    type: str  # e.g., one_to_many, many_to_many, one_to_one

    class Config:
        populate_by_name = True

class FlowStep(BaseModel):
    step: int
    description: str

class FlowModel(BaseModel):
    name: str
    steps: List[FlowStep]

class PermissionModel(BaseModel):
    role: str
    resource: str
    actions: List[str]  # e.g. ["create", "read", "update", "delete"]

class SystemDesignModel(BaseModel):
    entities: List[EntityModel]
    flows: List[FlowModel]
    relationships: List[RelationshipModel]
    permissions: List[PermissionModel]

# --- Master Schema Components ---

# UI Schema
class ComponentModel(BaseModel):
    id: str
    type: str  # e.g., button, table, form, input, chart
    label: str
    api_endpoint: Optional[str] = Field(None, description="API endpoint this component interacts with")
    actions: Optional[List[str]] = None

class PageModel(BaseModel):
    id: str
    title: str
    route: str
    components: List[ComponentModel]
    allowed_roles: List[str] = Field(..., description="Roles permitted to access this page")

# Database Schema
class ColumnModel(BaseModel):
    name: str
    type: str  # e.g. TEXT, INTEGER, BOOLEAN, TIMESTAMP
    primary_key: bool = False
    nullable: bool = True
    references: Optional[str] = Field(None, description="Format: table_name.column_name")
    unique: bool = False
    on_delete: Optional[str] = "CASCADE"
    on_update: Optional[str] = "CASCADE"

class TableModel(BaseModel):
    name: str
    columns: List[ColumnModel]

class DatabaseModel(BaseModel):
    tables: List[TableModel]

# API Schema
class ApiParameterModel(BaseModel):
    name: str
    type: str
    required: bool = True

class ApiEndpointModel(BaseModel):
    path: str
    method: str  # GET, POST, PUT, DELETE
    description: str
    allowed_roles: List[str]
    parameters: Optional[List[ApiParameterModel]] = Field(default_factory=list)
    response_fields: List[str] = Field(..., description="Fields returned by the API response")

# Business Rules Schema
class BusinessRuleModel(BaseModel):
    id: str
    entity: str = Field(..., description="Entity this rule applies to")
    rule_name: str
    condition: str = Field(..., description="Condition logic (e.g. price > 0)")
    error_message: str

class ValidationReportModel(BaseModel):
    uiApi: bool = True
    apiDb: bool = True
    authConsistency: bool = True
    details: List[str] = Field(default_factory=list)

class RepairReportModel(BaseModel):
    attempts: int = 0
    regeneratedComponent: str = "NONE" # "UI" | "API" | "DB" | "AUTH" | "NONE"
    errorsFixed: List[str] = Field(default_factory=list)

# Master App Schema
class AppSchema(BaseModel):
    appName: str
    roles: List[str]
    pages: List[PageModel]
    database: DatabaseModel
    apis: List[ApiEndpointModel]
    businessRules: List[BusinessRuleModel]
    permissions: Optional[List[PermissionModel]] = Field(default_factory=list)
    validationReport: Optional[ValidationReportModel] = Field(default_factory=ValidationReportModel)
    repairReport: Optional[RepairReportModel] = Field(default_factory=RepairReportModel)
    assumptions: List[str] = Field(default_factory=list)
    schemaVersion: str = "1.0"
    confidenceScore: float = 1.0
    conflictReport: Optional[str] = None

    # Model validators can be added here or in the validator.py stage
