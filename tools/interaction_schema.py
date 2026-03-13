"""
Tool interaction schema: JSON-compatible, UI-friendly descriptions for human-in-the-loop steps.

The frontend (e.g. React) uses these schemas to render approval, forms, file upload, and
password inputs. All schemas are plain dicts suitable for JSON serialization.
"""
from __future__ import annotations

from typing import Any, Dict, List, TypedDict

# --- Interaction types (for schema["type"]) ---

TYPE_APPROVAL = "approval"
TYPE_FORM = "form"
TYPE_FILE_UPLOAD = "file_upload"

# --- Schema building helpers (optional; schemas can be built as plain dicts) ---


class FormFieldSchema(TypedDict, total=False):
    """Schema for a single form field."""

    name: str
    type: str  # "text", "password", "number", "checkbox", etc.
    label: str
    required: bool
    placeholder: str
    default: Any


class ToolInteractionSchema:
    """
    Describes the UI that the frontend must render for a step waiting on user interaction.
    All attributes are JSON-serializable. No Temporal or engine imports.
    """

    @staticmethod
    def approval(
        title: str = "Approve Step",
        message: str = "Please review and approve to continue.",
        **extra: Any,
    ) -> Dict[str, Any]:
        """Build an approval interaction schema. User can approve or reject."""
        schema: Dict[str, Any] = {
            "type": TYPE_APPROVAL,
            "title": title,
            "message": message,
        }
        schema.update(extra)
        return schema

    @staticmethod
    def form(
        fields: List[Dict[str, Any]],
        title: str = "Form",
        submit_label: str = "Submit",
        **extra: Any,
    ) -> Dict[str, Any]:
        """Build a form interaction schema. fields: list of {name, type, label, ...}."""
        schema: Dict[str, Any] = {
            "type": TYPE_FORM,
            "title": title,
            "fields": fields,
            "submit_label": submit_label,
        }
        schema.update(extra)
        return schema

    @staticmethod
    def password_field(
        name: str = "password",
        label: str = "Password",
        **extra: Any,
    ) -> Dict[str, Any]:
        """Single password field for use in form()."""
        field: Dict[str, Any] = {"name": name, "type": "password", "label": label}
        field.update(extra)
        return field

    @staticmethod
    def file_upload(
        title: str = "Upload Files",
        description: str = "Upload required files before continuing.",
        multiple: bool = True,
        **extra: Any,
    ) -> Dict[str, Any]:
        """Build a file upload interaction schema."""
        schema: Dict[str, Any] = {
            "type": TYPE_FILE_UPLOAD,
            "title": title,
            "description": description,
            "multiple": multiple,
        }
        schema.update(extra)
        return schema
