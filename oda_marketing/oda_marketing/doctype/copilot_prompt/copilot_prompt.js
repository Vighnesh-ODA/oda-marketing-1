// Copyright (c) 2026, Optimum Data Analytics and contributors
// For license information, please see license.txt

frappe.ui.form.on("Copilot Prompt", {
	setup(frm) {
		frm.get_docfield("prompt").wrap = 1;
	},
	refresh(frm) {
		const has_builtin =
			frm.doc.prompt_type !== "Evaluation Criteria" || ["", "Blog"].includes(frm.doc.content_type || "");
		if (frm.is_new() || !has_builtin) return;
		frm.add_custom_button(__("Load Built-in Text"), async () => {
			const { message } = await frm.call("get_builtin_text");
			if (!message) return;
			await frm.set_value("prompt", message);
			frappe.show_alert({ message: __("Built-in text loaded. Save to use it."), indicator: "blue" });
		});
	},
});
