// AI rewrite comparison dialog (#aiRewriteModal in components/review_modal.html).
// Returns open(quill, triggerButton), shared by the review notes and every dish's notes.
// onAccept is called after an accepted rewrite has been put into the editor.
function createAiRewriter({ onAccept }) {
    const aiRewriteModalEl = document.getElementById('aiRewriteModal');
    const aiRewriteModal = new bootstrap.Modal(aiRewriteModalEl);
    const originalPanel = document.getElementById('aiRewriteOriginal');
    const resultPanel = document.getElementById('aiRewriteResult');
    const editablePanel = document.getElementById('aiRewriteEditable');
    const copyOriginalBtn = document.getElementById('aiCopyOriginalBtn');
    const copyResultBtn = document.getElementById('aiCopyResultBtn');
    const aiErrorDiv = document.getElementById('aiRewriteError');
    const acceptBtn = document.getElementById('aiRewriteAcceptBtn');
    const rejectBtn = document.getElementById('aiRewriteRejectBtn');
    let pendingRewrite = '';
    let activeRewriteQuill = null;
    let activeTriggerBtn = null;

    async function open(quill, triggerBtn) {
        if (!quill) return;
        const text = quill.getText().trim();
        if (!text) return;

        activeRewriteQuill = quill;
        activeTriggerBtn = triggerBtn;

        originalPanel.textContent = text;
        resultPanel.innerHTML = '<div class="d-flex align-items-center gap-2 text-muted"><div class="spinner-border spinner-border-sm"></div> Rewriting…</div>';
        aiErrorDiv.style.display = 'none';
        acceptBtn.disabled = true;
        pendingRewrite = '';

        triggerBtn.disabled = true;
        triggerBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Rewriting…';

        aiRewriteModal.show();

        try {
            const response = await fetch('/api/review/ai-rewrite/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCsrfToken(),
                },
                body: JSON.stringify({ text }),
            });
            const data = await response.json();
            if (!response.ok || data.error) throw new Error(data.error || 'Unexpected error');
            pendingRewrite = data.rewritten;
            resultPanel.textContent = pendingRewrite;
            copyResultBtn.disabled = false;
            editablePanel.value = pendingRewrite;
            acceptBtn.disabled = false;
        } catch (err) {
            resultPanel.textContent = '';
            aiErrorDiv.textContent = err.message === 'AI service unavailable'
                ? 'AI rewrite is currently unavailable. Please try again later.'
                : 'Rewrite failed. Please try again.';
            aiErrorDiv.style.display = 'block';
        } finally {
            if (activeTriggerBtn) {
                activeTriggerBtn.disabled = false;
                activeTriggerBtn.innerHTML = '<i class="bi bi-stars"></i> Rewrite with AI';
            }
        }
    }

    copyOriginalBtn.addEventListener('click', function () {
        editablePanel.value = originalPanel.textContent;
    });

    copyResultBtn.addEventListener('click', function () {
        editablePanel.value = resultPanel.textContent;
    });

    acceptBtn.addEventListener('click', function () {
        const text = editablePanel.value.trim() || pendingRewrite;
        if (text && activeRewriteQuill) {
            activeRewriteQuill.clipboard.dangerouslyPasteHTML(
                escapeHtml(text).replace(/\n/g, '<br>')
            );
            onAccept();
        }
        aiRewriteModal.hide();
    });

    rejectBtn.addEventListener('click', function () {
        aiRewriteModal.hide();
    });

    aiRewriteModalEl.addEventListener('hidden.bs.modal', function () {
        pendingRewrite = '';
        resultPanel.textContent = '';
        editablePanel.value = '';
        copyResultBtn.disabled = true;
        aiErrorDiv.style.display = 'none';
        acceptBtn.disabled = true;
        activeRewriteQuill = null;
        activeTriggerBtn = null;
    });

    return open;
}
