// The review modal's last step: a read-only summary of formData.
// onEdit(stepIndex) is called when a section's Edit button is clicked.
function renderReviewSummary(formData, { onEdit }) {
    const summaryDiv = document.getElementById('reviewSummary');
    const isFoodFestival = (formData.targetType || 'restaurant') === 'food_festival';
    const target = (isFoodFestival ? formData.food_festival : formData.restaurant) || {};

    let summaryHtml = '';

    // Basic Info Section
    summaryHtml += '<div class="card mb-3">';
    summaryHtml += '<div class="card-header d-flex justify-content-between align-items-center bg-light">';
    summaryHtml += '<h6 class="mb-0"><i class="bi bi-info-circle me-2"></i>Basic Information</h6>';
    summaryHtml += '<button type="button" class="btn btn-sm btn-outline-primary edit-section-btn" data-target-step="0">';
    summaryHtml += '<i class="bi bi-pencil"></i> Edit</button>';
    summaryHtml += '</div>';
    summaryHtml += '<div class="card-body">';
    summaryHtml += `<p class="mb-2"><strong>${isFoodFestival ? 'Food Festival' : 'Restaurant'}:</strong> ${escapeHtml(target.name || 'N/A')}</p>`;
    summaryHtml += `<p class="mb-2"><strong>Visit Date:</strong> ${escapeHtml(formData.basicInfo.visitDate || 'N/A')}</p>`;
    if (formData.basicInfo.entryTime) {
        summaryHtml += `<p class="mb-2"><strong>Time:</strong> ${escapeHtml(formData.basicInfo.entryTime)}</p>`;
    }
    summaryHtml += `<p class="mb-0"><strong>Party Size:</strong> ${escapeHtml(formData.basicInfo.partySize || '1')} people</p>`;
    summaryHtml += '</div></div>';

    // New Restaurant Address Section (only shown when adding a brand new restaurant)
    if (!isFoodFestival && target.mode === 'new' && (target.address || target.city || target.province || target.country || target.postalCode)) {
        summaryHtml += '<div class="card mb-3">';
        summaryHtml += '<div class="card-header d-flex justify-content-between align-items-center bg-light">';
        summaryHtml += '<h6 class="mb-0"><i class="bi bi-geo-alt me-2"></i>New Restaurant Location</h6>';
        summaryHtml += '<button type="button" class="btn btn-sm btn-outline-primary edit-section-btn" data-target-step="0">';
        summaryHtml += '<i class="bi bi-pencil"></i> Edit</button>';
        summaryHtml += '</div>';
        summaryHtml += '<div class="card-body">';
        if (target.address) summaryHtml += `<p class="mb-2"><strong>Address:</strong> ${escapeHtml(target.address)}</p>`;
        if (target.city) summaryHtml += `<p class="mb-2"><strong>City:</strong> ${escapeHtml(target.city)}</p>`;
        if (target.province) summaryHtml += `<p class="mb-2"><strong>Province/State:</strong> ${escapeHtml(target.province)}</p>`;
        if (target.country) summaryHtml += `<p class="mb-2"><strong>Country:</strong> ${escapeHtml(target.country)}</p>`;
        if (target.postalCode) summaryHtml += `<p class="mb-0"><strong>Postal Code:</strong> ${escapeHtml(target.postalCode)}</p>`;
        summaryHtml += '</div></div>';
    } else if (isFoodFestival && target.mode === 'new' && (target.city || target.country || target.startDate || target.endDate)) {
        summaryHtml += '<div class="card mb-3">';
        summaryHtml += '<div class="card-header d-flex justify-content-between align-items-center bg-light">';
        summaryHtml += '<h6 class="mb-0"><i class="bi bi-geo-alt me-2"></i>New Food Festival Details</h6>';
        summaryHtml += '<button type="button" class="btn btn-sm btn-outline-primary edit-section-btn" data-target-step="0">';
        summaryHtml += '<i class="bi bi-pencil"></i> Edit</button>';
        summaryHtml += '</div>';
        summaryHtml += '<div class="card-body">';
        if (target.city) summaryHtml += `<p class="mb-2"><strong>City:</strong> ${escapeHtml(target.city)}</p>`;
        if (target.country) summaryHtml += `<p class="mb-2"><strong>Country:</strong> ${escapeHtml(target.country)}</p>`;
        if (target.startDate) summaryHtml += `<p class="mb-2"><strong>Start Date:</strong> ${escapeHtml(target.startDate)}</p>`;
        if (target.endDate) summaryHtml += `<p class="mb-0"><strong>End Date:</strong> ${escapeHtml(target.endDate)}</p>`;
        summaryHtml += '</div></div>';
    }

    // Rating Section
    summaryHtml += '<div class="card mb-3">';
    summaryHtml += '<div class="card-header d-flex justify-content-between align-items-center bg-light">';
    summaryHtml += '<h6 class="mb-0"><i class="bi bi-star me-2"></i>Rating & Notes</h6>';
    summaryHtml += '<button type="button" class="btn btn-sm btn-outline-primary edit-section-btn" data-target-step="1">';
    summaryHtml += '<i class="bi bi-pencil"></i> Edit</button>';
    summaryHtml += '</div>';
    summaryHtml += '<div class="card-body">';
    summaryHtml += '<div class="mb-3">';
    summaryHtml += `<strong>Overall Rating:</strong> <span class="badge bg-primary fs-6 ms-2">${escapeHtml(formData.rating.overall)}/100</span>`;
    summaryHtml += '</div>';
    if (formData.rating.title) {
        summaryHtml += `<div class="mb-2"><strong>Title:</strong> "${escapeHtml(formData.rating.title)}"</div>`;
    }
    summaryHtml += '<div class="row mb-2">';
    summaryHtml += '<div class="col-md-6">';
    summaryHtml += `<strong>Ambiance:</strong> <span class="badge bg-secondary">${escapeHtml(formData.rating.ambiance)}/100</span>`;
    summaryHtml += '</div>';
    summaryHtml += '<div class="col-md-6">';
    summaryHtml += `<strong>Service:</strong> <span class="badge bg-secondary">${escapeHtml(formData.rating.service)}/100</span>`;
    summaryHtml += '</div></div>';
    if (formData.rating.notes) {
        summaryHtml += `<div class="mt-3"><strong>Notes:</strong><div class="border-start border-3 border-primary ps-3 mt-2">${formData.rating.notes}</div></div>`;
    }
    summaryHtml += '</div></div>';

    // Dishes Section
    summaryHtml += '<div class="card mb-3">';
    summaryHtml += '<div class="card-header d-flex justify-content-between align-items-center bg-light">';
    summaryHtml += '<h6 class="mb-0"><i class="bi bi-egg-fried me-2"></i>Dishes</h6>';
    summaryHtml += '<button type="button" class="btn btn-sm btn-outline-primary edit-section-btn" data-target-step="2">';
    summaryHtml += '<i class="bi bi-pencil"></i> Edit</button>';
    summaryHtml += '</div>';
    summaryHtml += '<div class="card-body">';
    if (formData.dishes.length > 0) {
        formData.dishes.forEach((dish, index) => {
            summaryHtml += '<div class="dish-summary-item mb-3 pb-3 border-bottom">';
            summaryHtml += '<div class="row">';
            if (dish.images && dish.images.length > 0) {
                summaryHtml += '<div class="col-md-3 mb-2 mb-md-0">';
                summaryHtml += '<div class="d-flex flex-wrap gap-1">';
                dish.images.forEach((img, imgIdx) => {
                    const src = typeof img === 'string' ? img : img.src;
                    summaryHtml += `<img src="${escapeHtml(src)}" alt="${escapeHtml(dish.name)}" class="dish-summary-image" data-dish-index="${index}" data-image-index="${imgIdx}" title="Click to enlarge" style="max-height: 80px; width: 80px; cursor: zoom-in;">`;
                });
                summaryHtml += '</div></div>';
                summaryHtml += '<div class="col-md-9">';
            } else {
                summaryHtml += '<div class="col-12">';
            }
            const costBadge = dish.cost ? ` <span class="badge bg-success">$${parseFloat(dish.cost).toFixed(2)}</span>` : '';
            summaryHtml += `<h6 class="mb-1">${index + 1}. ${escapeHtml(dish.name)} <span class="badge bg-primary">${escapeHtml(dish.rating)}/100</span>${costBadge}</h6>`;
            if (isFoodFestival && dish.restaurant && dish.restaurant.name) {
                summaryHtml += `<div class="mb-2"><span class="badge bg-light text-dark border"><i class="bi bi-shop"></i> ${escapeHtml(dish.restaurant.name)}</span></div>`;
            }
            // Show encyclopedia link if any (only one allowed per dish)
            if (dish.encyclopedia_ids && dish.encyclopedia_ids.length > 0) {
                const entry = dish.encyclopedia_ids[0];
                summaryHtml += `<div class="mb-2"><span class="badge bg-info"><i class="bi bi-book"></i> ${escapeHtml(entry.name)}</span></div>`;
            }
            if (dish.notes) {
                summaryHtml += `<p class="text-muted mb-0 small">${dish.notes}</p>`;
            }
            summaryHtml += '</div></div></div>';
        });
    } else {
        summaryHtml += '<p class="text-muted mb-0">No dishes added</p>';
    }
    summaryHtml += '</div></div>';

    summaryDiv.innerHTML = summaryHtml;

    // Click a dish photo to enlarge it
    summaryDiv.querySelectorAll('.dish-summary-image').forEach(imgEl => {
        imgEl.addEventListener('click', function() {
            const dish = formData.dishes[parseInt(this.dataset.dishIndex)];
            openImagePreview(dish.images, parseInt(this.dataset.imageIndex));
        });
    });

    // Add event listeners to edit buttons
    document.querySelectorAll('.edit-section-btn').forEach(btn => {
        btn.addEventListener('click', () => onEdit(parseInt(btn.dataset.targetStep)));
    });
}
