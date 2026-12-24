# Copyright (c) 2026, Optimum Data Analytics and contributors
# For license information, please see license.txt

import os
from urllib.parse import urlsplit

import frappe
from frappe import _
from frappe.utils import get_site_path

# Keep in sync with ALLOWED_FILE_TYPES in content_item.js
ALLOWED_EXTENSIONS = (".md", ".markdown", ".png", ".svg", ".jpeg", ".jpg", ".webp", ".gif")


def get_unsupported_extension(file_url):
	"""Return the extension (or name) of a file a Content Item may not hold, None if it is allowed."""
	value = str(file_url or "").strip()
	if not value or value.lower().startswith(("http://", "https://")):
		return None
	path = urlsplit(value).path
	extension = os.path.splitext(path)[1].lower()
	return None if extension in ALLOWED_EXTENSIONS else extension or os.path.basename(path) or value


def validate_content_item_file(doc, method=None):
	"""File hook: the sidebar, drag and drop and the API follow the same rule as the draft fields."""
	if doc.attached_to_doctype != "Content Item" or doc.is_folder:
		return

	def unsupported(file_doc):
		if file_doc.is_remote_file:
			return None
		# Compared as stored: "#" and "?" are legal in a file name.
		for value in (file_doc.file_name, file_doc.file_url):
			if value and not value.lower().endswith(ALLOWED_EXTENSIONS):
				return os.path.splitext(value)[1].lower() or value
		return None

	extension = unsupported(doc)
	if not extension:
		return

	# Files attached before this rule existed can still be edited, e.g. made private.
	before = doc.get_doc_before_save()
	if (
		before
		and (before.attached_to_doctype, before.attached_to_name) == (doc.attached_to_doctype, doc.attached_to_name)
		and unsupported(before) == extension
	):
		return

	frappe.throw(
		_("<b>{0}</b> cannot be attached to a Content Item. Only Markdown files (.md, .markdown), images (.png, .svg, .jpeg, .jpg, .webp, .gif) and web links are allowed.").format(
			frappe.utils.escape_html(doc.file_name or extension)
		),
		title=_("File Type Not Allowed"),
	)


def resolve_site_file(file_url, max_bytes, attached_to=None):
	"""Resolve a Frappe File under site storage and enforce ownership and size limits."""
	path = urlsplit(str(file_url or "")).path
	if not path.startswith(("/files/", "/private/files/")):
		frappe.throw(_("The file must be a site attachment."), frappe.ValidationError)

	# Several File records can share one file_url, so look for the one attached to this document first.
	file_name = None
	if attached_to:
		file_name = frappe.db.get_value(
			"File",
			{"file_url": path, "attached_to_doctype": attached_to[0], "attached_to_name": attached_to[1]},
			"name",
		)
	if not file_name:
		file_name = frappe.db.get_value("File", {"file_url": path}, "name")
	if not file_name:
		return None, None

	file_doc = frappe.get_doc("File", file_name)
	file_doc.check_permission("read")
	if attached_to and (
		file_doc.attached_to_doctype != attached_to[0]
		or file_doc.attached_to_name != attached_to[1]
	):
		frappe.throw(_("The file is not attached to this Content Item."), frappe.PermissionError)

	full_path = os.path.realpath(file_doc.get_full_path())
	site_roots = (
		os.path.realpath(get_site_path("public", "files")),
		os.path.realpath(get_site_path("private", "files")),
	)
	if not any(os.path.commonpath((root, full_path)) == root for root in site_roots):
		frappe.throw(_("The file path is outside the site's file storage."), frappe.PermissionError)

	if os.path.getsize(full_path) > max_bytes:
		frappe.throw(_("The file exceeds the maximum supported size."), frappe.ValidationError)

	return file_doc, full_path
