// Dish rating edit mode for the Tried tab of the dishes page
// (templates/review_dish/list.html). Staff toggle edit mode, then type a 0-100
// rating into any row; it saves on change (blur or Enter). Enter moves to the
// next row, Escape puts the saved value back. Edit mode is remembered across
// reloads (filters, sorting, pagination) for the browser tab.

document.addEventListener('DOMContentLoaded', function() {
    const toggle = document.getElementById('editModeToggle');
    const table = document.getElementById('dishesTable');
    if (!toggle || !table) return;

    const STORAGE_KEY = 'reviewDishEditMode';

    function getCookie(name) {
        const match = document.cookie.split(';').map(c => c.trim()).find(c => c.startsWith(name + '='));
        return match ? decodeURIComponent(match.substring(name.length + 1)) : null;
    }

    function readStored() {
        try { return sessionStorage.getItem(STORAGE_KEY) === '1'; } catch (err) { return false; }
    }

    function writeStored(on) {
        try { sessionStorage.setItem(STORAGE_KEY, on ? '1' : '0'); } catch (err) { /* storage blocked */ }
    }

    function setEditMode(on) {
        table.classList.toggle('edit-mode', on);
        table.querySelectorAll('.rating-cell').forEach(cell => {
            cell.querySelector('.rating-display').classList.toggle('d-none', on);
            const edit = cell.querySelector('.rating-edit');
            if (edit) edit.classList.toggle('d-none', !on);
        });
        toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
        toggle.classList.toggle('btn-warning', on);
        toggle.classList.toggle('btn-outline-secondary', !on);
        toggle.querySelector('.edit-mode-label').textContent = on ? 'Done editing' : 'Edit ratings';
        writeStored(on);
    }

    function barClass(rating) {
        if (rating >= 80) return 'bg-success';
        if (rating >= 60) return 'bg-info';
        if (rating >= 40) return 'bg-warning';
        return 'bg-danger';
    }

    // Mirrors templates/review_dish/_rating_display.html
    function renderDisplay(cell, rating) {
        const display = cell.querySelector('.rating-display');
        if (rating === null) {
            display.innerHTML = '<span class="text-muted">—</span>';
            return;
        }
        display.innerHTML = `
            <div class="d-flex align-items-center justify-content-center gap-1">
                <i class="bi bi-star-fill text-warning"></i>
                <span class="fw-semibold">${rating}</span>
            </div>
            <div class="progress" style="height: 4px; width: 60px; margin: 2px auto 0;">
                <div class="progress-bar ${barClass(rating)}" role="progressbar"
                     style="width: ${rating}%" aria-valuenow="${rating}"
                     aria-valuemin="0" aria-valuemax="100"></div>
            </div>`;
    }

    // Returns the parsed rating (int or null), or undefined if invalid.
    function parse(input) {
        const raw = input.value.trim();
        if (raw === '') return null;
        if (!/^\d+$/.test(raw)) return undefined;
        const value = parseInt(raw, 10);
        return value >= 0 && value <= 100 ? value : undefined;
    }

    function flash(input, cls) {
        input.classList.remove('is-valid', 'is-invalid');
        input.classList.add(cls);
        if (cls === 'is-valid') setTimeout(() => input.classList.remove('is-valid'), 1200);
    }

    function save(input) {
        const value = parse(input);
        if (value === undefined) {
            flash(input, 'is-invalid');
            input.title = 'Enter a whole number from 0 to 100, or leave blank to clear';
            return;
        }
        input.title = '';
        const original = input.dataset.original === '' ? null : parseInt(input.dataset.original, 10);
        if (value === original) {
            input.classList.remove('is-invalid');
            return;
        }

        input.disabled = true;
        fetch(input.dataset.url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCookie('csrftoken')
            },
            body: JSON.stringify({ dish_rating: value })
        })
        .then(response => response.json())
        .then(data => {
            if (!data.success) throw new Error(data.error || 'Failed to save rating');
            const saved = data.dish.dish_rating;
            input.dataset.original = saved === null ? '' : String(saved);
            input.value = input.dataset.original;
            renderDisplay(input.closest('.rating-cell'), saved);
            flash(input, 'is-valid');
        })
        .catch(error => {
            console.error('Dish rating error:', error);
            input.value = input.dataset.original;
            flash(input, 'is-invalid');
            input.title = 'Could not save the rating. Please try again.';
        })
        .finally(() => { input.disabled = false; });
    }

    toggle.addEventListener('click', () => setEditMode(!table.classList.contains('edit-mode')));

    table.addEventListener('change', function(e) {
        if (e.target.matches('.rating-input')) save(e.target);
    });

    table.addEventListener('keydown', function(e) {
        const input = e.target;
        if (!input.matches('.rating-input')) return;
        if (e.key === 'Escape') {
            input.value = input.dataset.original;
            input.classList.remove('is-invalid');
            input.title = '';
        } else if (e.key === 'Enter') {
            e.preventDefault();
            const inputs = Array.from(table.querySelectorAll('.rating-input'));
            const next = inputs[inputs.indexOf(input) + 1];
            // Moving focus fires 'change' (and saves) on this input
            if (next) {
                next.focus();
                next.select();
            } else {
                input.blur();
            }
        }
    });

    if (readStored()) setEditMode(true);
});
