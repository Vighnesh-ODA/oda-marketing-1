// Copyright (c) 2026, Optimum Data Analytics and contributors
// For license information, please see license.txt

// Keep in sync with ALLOWED_EXTENSIONS in file_security.py, which enforces this on the server.
const ALLOWED_FILE_TYPES = [".md", ".markdown", ".png", ".svg", ".jpeg", ".jpg", ".webp", ".gif"];

// Offer only allowed file types in the draft fields and the sidebar's Attachments button.
function restrict_file_pickers(frm) {
	["content_file_1", "content_file_2", "content_file_3"].forEach(field => {
		frm.set_df_property(field, "options", { restrictions: { allowed_file_types: ALLOWED_FILE_TYPES } });
	});

	const attachments = frm.attachments;
	if (!attachments) return;
	// Frappe's own new_attachment has no option for file types.
	attachments.new_attachment = (fieldname) => new frappe.ui.FileUploader({
		doctype: frm.doctype,
		docname: frm.docname,
		fieldname,
		frm,
		folder: "Home/Attachments",
		make_attachments_public: frm.meta.make_attachments_public,
		restrictions: { allowed_file_types: ALLOWED_FILE_TYPES },
		on_success: (file_doc) => attachments.attachment_uploaded(file_doc)
	});
}

function queueCopilotReview(frm, method, args, message) {
	frappe.show_progress(__("Marketing Copilot Review"), 5, 100, __("Queuing AI Copilot review..."));
	frappe.call({
		method,
		args,
		freeze: true,
		freeze_message: message,
		callback(r) {
			if (r && r.message && r.message.queued) {
				frappe.show_progress(__("Marketing Copilot Review"), 5, 100, __("Review queued..."));
				frm.reload_doc();
			}
		},
		error() {
			frappe.hide_progress();
			frappe.show_alert({ message: __("Could not queue the AI review."), indicator: "red" });
			frm.reload_doc();
		}
	});
}

// Non-leads cannot read the AI fields. The server sends them their own reviews in __onload.
function get_review_count(frm, review_type) {
	const own_count = (frm.doc.__onload || {}).copilot_review_count;
	if (own_count !== undefined) return own_count;
	return (frm.doc.ai_reviews || []).filter(r => r.review_type === review_type).length;
}

const COPILOT_REPORT_CSS = `
.copilot-report { border: 1px solid var(--border-color); border-radius: 10px; padding: 16px 18px; margin-bottom: 16px; }
.copilot-report-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; }
.copilot-report-score { font-size: 28px; font-weight: 700; line-height: 1.1; }
.copilot-report-who { font-weight: 600; }
.copilot-report-meta { color: var(--text-muted); font-size: 12px; }
.copilot-report-bars { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px 20px; margin-top: 14px; }
.copilot-report-bar-label { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 4px; }
.copilot-report-track { height: 6px; border-radius: 3px; background: var(--gray-200); overflow: hidden; }
.copilot-report-track > div { height: 100%; border-radius: 3px; }
.copilot-report-section { margin-top: 18px; padding-left: 12px; border-left: 3px solid var(--border-color); overflow-wrap: anywhere; }
.copilot-report-title { font-weight: 600; font-size: 14px; margin-bottom: 6px; }
summary.copilot-report-title { cursor: pointer; margin-bottom: 0; }
details[open] > summary.copilot-report-title { margin-bottom: 6px; }
.copilot-report-section h5 { font-size: 13px; font-weight: 600; margin: 12px 0 4px; }
.copilot-report-section ul, .copilot-report-section ol { padding-left: 20px; margin-bottom: 8px; }
.copilot-report-section li { margin-bottom: 4px; }
.copilot-report-section li > p, .copilot-report-section p:last-child { margin-bottom: 0; }
.copilot-report-section table { width: 100%; margin-bottom: 8px; }
.copilot-report-section td, .copilot-report-section th { border: 1px solid var(--border-color); padding: 4px 8px; }
`;

// report comes from build_report in ai_engine/feedback_view.py, which sanitises each section's html.
function copilot_report_html(report) {
	const esc = (value) => frappe.utils.escape_html(String(value ?? ""));
	const color = (value) => `var(--${value >= (report.threshold || 80) ? "green" : value >= 50 ? "orange" : "red"}-500)`;
	const has_score = report.score !== null && report.score !== undefined;
	const who = { Writer: __("Writer Review"), Reviewer: __("Reviewer Review") }[report.review_type];

	const bars = (report.sub_scores || []).map(({ label, value }) => `
		<div>
			<div class="copilot-report-bar-label"><span>${esc(__(label))}</span><b>${esc(value)}%</b></div>
			<div class="copilot-report-track"><div style="width: ${Number(value)}%; background: ${color(value)};"></div></div>
		</div>`).join("");
	const sections = (report.sections || []).map(({ title, tone, html, collapsed }) => {
		const style = `class="copilot-report-section" style="border-left-color: var(--${esc(tone)}-500);"`;
		if (collapsed) {
			return `<details ${style}><summary class="copilot-report-title">${esc(__(title))}</summary>${html}</details>`;
		}
		return `<div ${style}>${title ? `<div class="copilot-report-title">${esc(__(title))}</div>` : ""}${html}</div>`;
	}).join("");

	return `
		<div class="copilot-report">
			<div class="copilot-report-head">
				${has_score ? `<span class="copilot-report-score" style="color: ${color(report.score)};">${esc(Math.round(report.score))}%</span>` : ""}
				${report.verdict ? `<span class="indicator-pill ${report.verdict === "Passed" ? "green" : "orange"}">${esc(__(report.verdict))}</span>` : ""}
				<div>
					${who ? `<div class="copilot-report-who">${who}</div>` : ""}
					<div class="copilot-report-meta">
						${[
							report.threshold ? __("Passing score {0}%", [esc(report.threshold)]) : "",
							report.reviewed_on ? esc(frappe.datetime.str_to_user(report.reviewed_on)) : ""
						].filter(Boolean).join(" · ")}
					</div>
				</div>
			</div>
			${bars ? `<div class="copilot-report-bars">${bars}</div>` : ""}
			${sections}
		</div>`;
}

function render_copilot_feedback(frm) {
	const field = frm.fields_dict.copilot_feedback_html;
	if (!field) return;
	const reports = (frm.doc.__onload || {}).copilot_reports || [];
	frm.set_df_property("copilot_feedback_html", "hidden", reports.length ? 0 : 1);
	frappe.dom.set_style(COPILOT_REPORT_CSS, "copilot-report-style");
	field.$wrapper.html(reports.map(copilot_report_html).join(""));
}

// Review history: show the formatted report instead of its Markdown source.
frappe.ui.form.on("Content Item AI Review", {
	form_render(frm, cdt, cdn) {
		const report = ((frm.doc.__onload || {}).copilot_history || {})[cdn];
		const grid_row = frm.fields_dict.ai_reviews.grid.grid_rows_by_docname[cdn];
		const field = grid_row && grid_row.grid_form && grid_row.grid_form.fields_dict.feedback;
		if (report && field) field.$wrapper.html(copilot_report_html(report));
	}
});

frappe.ui.form.on("Content Item", {
	setup(frm) {
		frm.set_query("content_type", function() {
			return {
				filters: {
					option_type: "Format",
					is_active: 1
				}
			};
		});

		frm.set_query("industry_domains", function() {
			return {
				filters: {
					option_type: "Industry Domain",
					is_active: 1
				}
			};
		});

		frm.set_query("reviewer_technical", function() {
			return {
				query: "oda_marketing.oda_marketing.doctype.content_item.content_item.get_reviewer_users",
				filters: {
					assigned_to: frm.doc.assigned_to || ""
				}
			};
		});

		frm.set_query("assigned_to", function() {
			return {
				query: "oda_marketing.oda_marketing.doctype.content_item.content_item.get_assigned_to_users",
				filters: {
					reviewer_technical: frm.doc.reviewer_technical || ""
				}
			};
		});
	},

	refresh(frm) {
		if (!frm.__ai_copilot_listener) {
			frm.__ai_copilot_listener = true;
			frappe.realtime.on("ai_copilot_progress", function(data) {
				if (!data || data.docname !== frm.doc.name) return;
				frappe.show_progress(__("Marketing Copilot Review"), data.progress || 0, 100, data.message || "");
				if (data.progress === 100 || data.progress === 0) {
					setTimeout(function() {
						frappe.hide_progress();
						frm.reload_doc().then(() => {
							frm.trigger("apply_role_field_permissions");
							frm.refresh_fields();
						});
					}, 500);
				}
			});
		}

		restrict_file_pickers(frm);
		frm.trigger("apply_role_field_permissions");
		frm.trigger("filter_workflow_actions");
		frm.trigger("update_description_inline_counter");

		if (frm.doc.content_calendar) {
			frm.add_custom_button(__("View Content Calendar"), function() {
				frappe.set_route("Form", "Content Calendar", frm.doc.content_calendar);
			}, __("Navigate"));
		}

		frappe.call({
			method: "oda_marketing.oda_marketing.doctype.content_item.content_item.get_ai_copilot_status",
			callback(res) {
				const settings = res && res.message ? res.message : {};
				const enableAi = settings.enable_ai_copilot;
				const maxWriterReviews = settings.max_writer_copilot_reviews_per_item || 2;
				const maxReviewerReviews = settings.max_reviewer_copilot_reviews_per_item || 2;

				if (!enableAi) {
					frm.set_df_property("ai_section", "hidden", 1);
					frm.set_df_property("ai_score", "hidden", 1);
					frm.set_df_property("ai_review_status", "hidden", 1);
					frm.set_df_property("copilot_feedback_html", "hidden", 1);
					frm.set_df_property("writer_copilot_feedback", "hidden", 1);
					frm.set_df_property("reviewer_copilot_feedback", "hidden", 1);
					frm.set_df_property("ai_reviews", "hidden", 1);
					return;
				}

				frm.set_df_property("ai_section", "hidden", 0);
				frm.set_df_property("ai_review_status", "hidden", 0);

				const currentUser = (frappe.session.user || "").toLowerCase();
				const assigned = (frm.doc.assigned_to || "").toLowerCase();
				const reviewer = (frm.doc.reviewer_technical || "").toLowerCase();
				const isWriter = currentUser === assigned;
				const isLead = (
					frappe.user.has_role("Marketing Lead") ||
					frappe.user.has_role("System Manager") ||
					frappe.session.user === "Administrator"
				) && !isWriter;
				const isReviewer = currentUser === reviewer;
				const hasDraft = !!(frm.doc.content_file_1 && String(frm.doc.content_file_1).trim());
				const activeReview = ["Queued", "In Progress"].includes(frm.doc.ai_review_status);

				if (!hasDraft || activeReview) return;

				const writerStates = ["Briefed", "In Progress", "In Revision"];
				const writerReviewCount = get_review_count(frm, "Writer");
				if (
					writerStates.includes(frm.doc.workflow_state) &&
					(isWriter || isLead) &&
					writerReviewCount < maxWriterReviews
				) {
					frm.add_custom_button(__("Run AI Copilot Review"), function() {
						queueCopilotReview(
							frm,
							"oda_marketing.oda_marketing.doctype.content_item.content_item.trigger_ai_copilot",
							{ docname: frm.doc.name },
							__("Queueing Writer Copilot review...")
						);
					}, __("Copilot"));
				}

				const reviewerReviewCount = get_review_count(frm, "Reviewer");
				if (
					(frm.doc.workflow_state === "In Review") &&
					(isReviewer || isLead) &&
					reviewerReviewCount < maxReviewerReviews
				) {
					frm.add_custom_button(__("Run Copilot Review (Reviewer)"), function() {
						const dialog = new frappe.ui.Dialog({
							title: __("Reviewer Copilot Instructions"),
							fields: [{
								label: __("Instructions for AI Copilot"),
								fieldname: "instructions",
								fieldtype: "Small Text",
								reqd: 1,
								description: __("Provide specific evaluation instructions for the AI Copilot.")
							}],
							primary_action_label: __("Run Copilot Review"),
							primary_action(values) {
								dialog.hide();
								queueCopilotReview(
									frm,
									"oda_marketing.oda_marketing.doctype.content_item.content_item.trigger_reviewer_copilot",
									{ docname: frm.doc.name, instructions: values.instructions },
									__("Queueing Reviewer Copilot review...")
								);
							}
						});
						dialog.show();
					}, __("Copilot"));
				}
			}
		});

	},
	apply_role_field_permissions(frm) {
		const current_user = (frappe.session.user || "").toLowerCase();
		const doc_assigned = (frm.doc.assigned_to || "").toLowerCase();

		const is_doc_writer = (current_user === doc_assigned);
		const is_global_lead = frappe.user.has_role("Marketing Lead") || frappe.user.has_role("System Manager") || frappe.session.user === "Administrator";
		const is_lead = is_global_lead && !is_doc_writer;

		// The server decides what is editable and enforces it on save (see EDITABLE_FIELDS).
		const editable = (frm.doc.__onload || {}).editable_fields;
		if (!is_lead && Array.isArray(editable)) {
			[
				"title", "content_type", "description", "industry_domains", "content_calendar",
				"planned_publish_date", "due_date", "assigned_to", "reviewer_technical",
				"reminder_1_days_before", "reminder_2_days_before", "risk_flag", "published_url",
				"content_file_1", "content_file_2", "content_file_3", "notes", "revision_feedback_notes"
			].forEach(field => frm.set_df_property(field, "read_only", editable.includes(field) ? 0 : 1));
		}
		if (is_lead) {
			frm.set_df_property("reviewer_copilot_instructions", "hidden", frm.doc.reviewer_copilot_instructions ? 0 : 1);
		}

		// Require revision feedback notes if state is In Revision
		if (frm.doc.workflow_state === "In Revision") {
			frm.set_df_property("revision_feedback_notes", "reqd", 1);
		}

		// Hidden for all users on form view (prompts are maintained in Copilot Prompt)
		frm.set_df_property("ai_generated_prompt", "hidden", 1);

		// Always keep AI reviews table grid read-only to prevent user edits
		frm.set_df_property("ai_reviews", "read_only", 1);

		if (is_lead) {
			// A Lead also sees the history. The latest reports are drawn by render_copilot_feedback.
			frm.set_df_property("ai_reviews", "hidden", (frm.doc.ai_reviews && frm.doc.ai_reviews.length > 0) ? 0 : 1);
		} else {
			// Includes a Lead who is this item's writer: they see only their own feedback panel
			["ai_score", "ai_reviews", "reviewer_copilot_instructions"]
				.forEach(field => frm.set_df_property(field, "hidden", 1));
		}
		// These hold the Markdown source of the reports.
		["writer_copilot_feedback", "reviewer_copilot_feedback"].forEach(field => frm.set_df_property(field, "hidden", 1));
		render_copilot_feedback(frm);

		frm.refresh_field("ai_score");
		frm.refresh_field("ai_review_status");
		frm.refresh_field("writer_copilot_feedback");
		frm.refresh_field("reviewer_copilot_feedback");
		frm.refresh_field("ai_reviews");
	},

	// Request Changes: ask for the notes first. Rejecting the promise cancels the workflow action.
	before_workflow_action(frm) {
		if (frm.selected_workflow_action !== "Request Changes") return;
		frappe.dom.unfreeze();
		return new Promise((resolve, reject) => {
			let saved = false;
			const dialog = new frappe.ui.Dialog({
				title: __("Request Changes"),
				fields: [{
					fieldname: "notes",
					fieldtype: "Small Text",
					label: __("Revision Notes"),
					reqd: 1,
					description: __("Tell the writer what to change. The notes appear under Feedback & Revisions."),
					// Only notes already entered in this review round, not those of an earlier one
					default: frm.doc.revision_notes_given_on ? frm.doc.revision_feedback_notes : ""
				}],
				primary_action_label: __("Request Changes"),
				primary_action({ notes }) {
					if (!(notes || "").trim()) {
						frappe.msgprint(__("Please enter the revision notes."));
						return;
					}
					dialog.disable_primary_action();
					frappe.xcall(
						"oda_marketing.oda_marketing.doctype.content_item.content_item.save_revision_notes",
						{ docname: frm.doc.name, notes }
					).then(() => {
						saved = true;
						dialog.hide();
						frappe.dom.freeze();
						resolve();
					}).catch(() => dialog.enable_primary_action());
				}
			});
			dialog.onhide = () => {
				if (saved) return;
				frappe.dom.freeze(); // Frappe unfreezes once more when the action ends
				frm.selected_workflow_action = null;
				reject();
			};
			dialog.show();
		});
	},

	// What this user may edit depends on the state, and the server sends that only when loading.
	after_workflow_action(frm) {
		return frm.reload_doc();
	},

	validate(frm) {
		const desc_val = frm.doc.description || frm.doc.topic;
		if (desc_val && String(desc_val).trim().length > 500) {
			const current_len = String(desc_val).trim().length;
			frappe.msgprint(__("<b>Description</b> exceeds maximum limit of 500 characters. (Current length: {0} characters)", [current_len]));
			frappe.validated = false;
			return;
		}

		if (!frm.events.validate_attachment_format(frm, "content_file_1", __("Primary Content Draft"))) {
			frappe.validated = false;
			return;
		}
		if (!frm.events.validate_attachment_format(frm, "content_file_2", __("Supporting Asset 1"))) {
			frappe.validated = false;
			return;
		}
		if (!frm.events.validate_attachment_format(frm, "content_file_3", __("Supporting Asset 2"))) {
			frappe.validated = false;
			return;
		}
	},

	validate_attachment_format(frm, fieldname, label) {
		const val = frm.doc[fieldname];
		if (!val) return true;
		const val_str = String(val).trim();
		if (!val_str) return true;

		const val_lower = val_str.toLowerCase();
		if (val_lower.startsWith("http://") || val_lower.startsWith("https://")) {
			return true;
		}

		const url_path = val_str.split("?")[0].split("#")[0];
		const ext = url_path.substring(url_path.lastIndexOf(".")).toLowerCase();

		if (!ALLOWED_FILE_TYPES.includes(ext)) {
			frappe.msgprint(__("<b>{0}</b> has an unsupported file format (<code>{1}</code>).<br>Only <b>Markdown files (.md, .markdown)</b>, <b>Images (.png, .svg, .jpeg, .jpg, .webp)</b>, or <b>Web links (http/https)</b> are permitted.<br><span style='color: #dc2626; font-weight: 600;'>PDF, DOCX, and other file formats are restricted.</span>", [label, ext || val_str]));
			return false;
		}
		return true;
	},

	content_file_1(frm) {
		frm.trigger("validate_attachment_format", "content_file_1", __("Primary Content Draft"));
	},

	content_file_2(frm) {
		frm.trigger("validate_attachment_format", "content_file_2", __("Supporting Asset 1"));
	},

	content_file_3(frm) {
		frm.trigger("validate_attachment_format", "content_file_3", __("Supporting Asset 2"));
	},

	description(frm) {
		frm.trigger("update_description_inline_counter");
	},

	topic(frm) {
		frm.trigger("update_description_inline_counter");
	},

	update_description_inline_counter(frm) {
		const desc_val = frm.doc.description || frm.doc.topic;
		const len = desc_val ? String(desc_val).trim().length : 0;
		const target_field = frm.doc.description !== undefined ? "description" : "topic";
		if (len > 500) {
			frm.set_df_property(target_field, "description", `<b style="color: #dc2626; font-weight: 600;">Description exceeds 500 characters limit (${len}/500)</b>`);
		} else if (len > 0) {
			frm.set_df_property(target_field, "description", `<span style="color: #6b7280;">Character count: ${len}/500</span>`);
		} else {
			frm.set_df_property(target_field, "description", "Maximum 500 characters allowed");
		}
	},

	filter_workflow_actions(frm) {
		const current_user = (frappe.session.user || "").toLowerCase();
		const doc_assigned = (frm.doc.assigned_to || "").toLowerCase();
		const doc_reviewer = (frm.doc.reviewer_technical || "").toLowerCase();

		const is_doc_writer = (current_user === doc_assigned);
		const is_doc_reviewer = (current_user === doc_reviewer);
		const is_global_lead = frappe.user.has_role("Marketing Lead") || frappe.user.has_role("System Manager") || frappe.session.user === "Administrator";
		const is_lead = is_global_lead && !is_doc_writer;

		const applyFilter = () => {
			if (!frm.page || !frm.page.wrapper) return;

			const hideAction = (label) => {
				const selector = [
					`.actions-btn-group .dropdown-menu li`,
					`.actions-btn-group .dropdown-menu .dropdown-item`,
					`.standard-actions .dropdown-menu li`,
					`.standard-actions .dropdown-menu .dropdown-item`,
					`.page-actions .dropdown-menu li`,
					`.page-actions .dropdown-menu .dropdown-item`,
					`[data-label='${label}']`
				].join(", ");

				frm.page.wrapper.find(selector).filter(function() {
					const t = $(this).text().trim();
					const dl = $(this).attr("data-label") || $(this).attr("data-action");
					return t === label || t.startsWith(label) || dl === label;
				}).hide();

				frm.page.wrapper.find(`button, a.btn`).filter(function() {
					const t = $(this).text().trim();
					const dl = $(this).attr("data-label") || $(this).attr("data-action");
					return (t === label || dl === label) && !$(this).hasClass("btn-primary-action");
				}).hide();
			};

			if (is_doc_writer) {
				// The assigned writer must NEVER see reviewer actions or publishing actions on their own deliverable
				hideAction(__("Request Changes"));
				hideAction("Request Changes");
				hideAction(__("Approve"));
				hideAction("Approve");
				hideAction(__("Publish"));
				hideAction("Publish");
			} else if (is_doc_reviewer && !is_lead) {
				// The assigned reviewer must NEVER see writer drafting actions or publishing actions
				hideAction(__("Start Work"));
				hideAction("Start Work");
				hideAction(__("Submit for Review"));
				hideAction("Submit for Review");
				hideAction(__("Resubmit Draft"));
				hideAction("Resubmit Draft");
				hideAction(__("Publish"));
				hideAction("Publish");
			}
		};

		applyFilter();
		setTimeout(applyFilter, 50);
		setTimeout(applyFilter, 150);
		setTimeout(applyFilter, 350);
		setTimeout(applyFilter, 700);
	}
});