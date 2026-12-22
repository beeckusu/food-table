// Review Modal JavaScript
// Handles the multi-step review creation and editing workflow. The larger pieces live in
// review_dishes.js, review_summary.js, review_search.js, review_images.js and
// review_ai_rewrite.js; components/review_modal_scripts.html loads them all.

document.addEventListener('DOMContentLoaded', function() {
    const modalElement = document.getElementById('reviewModal');
    if (!modalElement) return; // Modal not present (user not authenticated)

    const modal = new bootstrap.Modal(modalElement);

    // UI Elements
    const stepIndicator = document.getElementById('reviewStepIndicator');
    const progressBar = document.getElementById('reviewProgressBar');
    const backBtn = document.getElementById('reviewBackBtn');
    const skipBtn = document.getElementById('reviewSkipBtn');
    const nextBtn = document.getElementById('reviewNextBtn');
    const cancelBtn = document.getElementById('reviewCancelBtn');
    const submitBtn = document.getElementById('reviewSubmitBtn');
    const saveDraftBtn = document.getElementById('reviewSaveDraftBtn');
    const errorDiv = document.getElementById('reviewFormError');

    // Step configuration
    const REVIEW_STEPS = [
        { id: 'basic-info', title: 'Basic Information', required: true },
        { id: 'rating', title: 'Rating & Notes', required: true },
        { id: 'dishes', title: 'Dishes', required: true },
        { id: 'confirm', title: 'Review & Confirm', required: true }
    ];

    function emptyFormData() {
        return { basicInfo: {}, restaurant: {}, food_festival: {}, rating: {}, dishes: [] };
    }

    // State management
    let currentStep = 0;
    let formData = emptyFormData();
    let hasUnsavedChanges = false;

    // Editing an existing review (set by openModalForEdit); null means create mode
    let editingReviewId = null;

    // When the edit trigger has data-stay-on-page="true", saving reloads the
    // current page instead of redirecting to the review's detail page.
    let stayOnPageAfterSave = false;

    // What the review is about: 'restaurant' or 'food_festival'
    let targetType = 'restaurant';

    // Restaurant picker mode: 'search' (pick existing) or 'new' (create restaurant)
    let restaurantMode = 'search';

    // Food festival picker mode: 'search' (pick existing) or 'new' (create food festival)
    let foodFestivalMode = 'search';

    // Google Places autocomplete for "new restaurant" address fields
    const MAPS_API_KEY = window.REVIEW_MAPS_API_KEY || '';
    let placesSessionUsed = false;

    // Quill editor for review notes — initialized lazily when Step 3 becomes visible
    let reviewNotesQuill = null;

    // Review-level images ({id, src} objects; id is null for newly-added images), populated on the rating step
    let reviewImages = [];

    // Draft manager (only used in create mode — edits skip drafts entirely)
    const draftManager = new ReviewDraftManager();

    const openAiRewrite = createAiRewriter({ onAccept: () => draftManager.markUnsaved() });
    const dishes = createReviewDishes({
        onChange: saveDishes,
        validate: validateCurrentStep,
        showError,
        hideError,
        openAiRewrite,
        mapsApiKey: MAPS_API_KEY
    });

    // Initialize modal trigger
    const openModalBtn = document.getElementById('openReviewModal');
    if (openModalBtn) {
        openModalBtn.addEventListener('click', function() {
            openModal();
        });
    }

    // Open modal for edit (triggered by elements with class "review-edit-trigger" and data-review-id)
    document.addEventListener('click', function(e) {
        const trigger = e.target.closest('.review-edit-trigger');
        if (trigger && trigger.dataset.reviewId) {
            e.preventDefault();
            stayOnPageAfterSave = trigger.dataset.stayOnPage === 'true';
            openModalForEdit(trigger.dataset.reviewId);
        }
    });

    // Open modal (create mode)
    async function openModal() {
        editingReviewId = null;
        stayOnPageAfterSave = false;
        document.getElementById('reviewModalLabel').textContent = 'Create New Review';

        // Check for existing drafts
        const draft = await draftManager.init();

        if (draft) {
            populateFormFields(draft.data);
            currentStep = REVIEW_STEPS.findIndex(s => s.id === draft.step);
            if (currentStep === -1) currentStep = 0;
        } else {
            // Start fresh
            currentStep = 0;
            formData = emptyFormData();
            hasUnsavedChanges = false;
            targetType = 'restaurant';
            restaurantMode = 'search';
            foodFestivalMode = 'search';
            placesSessionUsed = false;
            applyTargetTypeUI();

            // Set default date to today
            const today = new Date().toISOString().split('T')[0];
            document.getElementById('reviewVisitDate').value = today;

            // Set default party size to 1
            document.getElementById('reviewPartySize').value = 1;
        }

        // Start autosave
        draftManager.startAutosave(
            () => REVIEW_STEPS[currentStep].id,
            () => formData
        );

        showStep(currentStep);
        modal.show();
    }

    // Open modal for editing an existing review
    async function openModalForEdit(reviewId) {
        editingReviewId = reviewId;
        currentStep = 0;
        formData = emptyFormData();
        hasUnsavedChanges = false;
        targetType = 'restaurant';
        restaurantMode = 'search';
        foodFestivalMode = 'search';
        placesSessionUsed = false;
        dishes.clear();
        applyTargetTypeUI();

        document.getElementById('reviewModalLabel').textContent = 'Edit Review';

        showStep(currentStep);
        modal.show();

        try {
            const response = await fetch(`/api/reviews/${reviewId}/edit-data/`);
            const data = await response.json();
            if (!data.success) {
                showError(data.error || 'Failed to load review data.');
                return;
            }
            populateFormFields(data.review);
            validateCurrentStep();
        } catch (error) {
            console.error('Error loading review for edit:', error);
            showError('Network error while loading review data.');
        }
    }

    // Populate all form fields from a formData-shaped object (draft restore or edit load)
    function populateFormFields(data) {
        formData = data;

        if (formData.basicInfo) {
            document.getElementById('reviewVisitDate').value = formData.basicInfo.visitDate || '';
            document.getElementById('reviewPartySize').value = formData.basicInfo.partySize || 1;
            document.getElementById('reviewEntryTime').value = formData.basicInfo.entryTime || '';
        }

        targetType = formData.targetType || 'restaurant';
        applyTargetTypeUI();

        if (targetType === 'food_festival' && formData.food_festival) {
            const f = formData.food_festival;
            if (f.mode === 'new') {
                switchToNewFoodFestivalMode();
                document.getElementById('reviewNewFoodFestivalName').value = f.name || '';
                document.getElementById('reviewNewFoodFestivalCity').value = f.city || '';
                document.getElementById('reviewNewFoodFestivalCountry').value = f.country || '';
                document.getElementById('reviewNewFoodFestivalStartDate').value = f.startDate || '';
                document.getElementById('reviewNewFoodFestivalEndDate').value = f.endDate || '';
                document.getElementById('reviewNewFoodFestivalWebsite').value = f.website || '';
            } else {
                switchToSearchFoodFestivalMode();
                document.getElementById('reviewFoodFestivalName').value = f.name || '';
                document.getElementById('reviewFoodFestivalId').value = f.id || '';
            }
        } else if (formData.restaurant) {
            const r = formData.restaurant;
            if (r.mode === 'new') {
                switchToNewRestaurantMode();
                document.getElementById('reviewNewRestaurantName').value = r.name || '';
                document.getElementById('reviewNewIsPopUp').checked = !!r.isPopUp;
                document.getElementById('reviewNewWebsite').value = r.website || '';
                document.getElementById('reviewAddress').value = r.address || '';
                document.getElementById('reviewCity').value = r.city || '';
                document.getElementById('reviewProvince').value = r.province || '';
                document.getElementById('reviewCountry').value = r.country || '';
                document.getElementById('reviewPostalCode').value = r.postalCode || '';
                document.getElementById('reviewNewPlaceId').value = r.googlePlaceId || '';
                document.getElementById('reviewNewWebsiteSection').style.display = r.isPopUp ? 'block' : 'none';
                document.getElementById('reviewNewAddressSection').style.display = r.isPopUp ? 'none' : 'block';
            } else {
                switchToSearchRestaurantMode();
                document.getElementById('reviewRestaurantName').value = r.name || '';
                document.getElementById('reviewRestaurantId').value = r.id || '';
            }
        }

        // Restore rating
        if (formData.rating) {
            document.getElementById('reviewOverallRating').value = formData.rating.overall ?? 50;
            document.getElementById('ratingValue').textContent = formData.rating.overall ?? 50;
            document.getElementById('reviewTitle').value = formData.rating.title || '';
            document.getElementById('reviewNotes').value = formData.rating.notes || '';
            document.getElementById('reviewAmbiance').value = formData.rating.ambiance ?? 50;
            document.getElementById('ambianceValue').textContent = formData.rating.ambiance ?? 50;
            document.getElementById('reviewService').value = formData.rating.service ?? 50;
            document.getElementById('serviceValue').textContent = formData.rating.service ?? 50;

            // Update character count
            const titleLength = (formData.rating.title || '').length;
            document.getElementById('titleCharCount').textContent = titleLength;

            // Restore review images
            reviewImages = (formData.rating.images || []).map(
                img => (typeof img === 'string' ? { id: null, src: img } : img)
            );
            renderReviewImagePreviews();
        }

        // Restore dishes
        if (formData.dishes && formData.dishes.length > 0) {
            dishes.load(formData.dishes, targetType === 'food_festival');
        }

        hasUnsavedChanges = false;
    }

    // Show specific step
    function showStep(stepIndex) {
        // Hide all steps
        document.querySelectorAll('.review-step').forEach(step => {
            step.style.display = 'none';
        });

        // Show current step
        const stepElement = document.getElementById(`step-${REVIEW_STEPS[stepIndex].id}`);
        if (stepElement) {
            stepElement.style.display = 'block';
        }

        // Initialize Quill editors now that their container is visible
        if (REVIEW_STEPS[stepIndex].id === 'rating') {
            if (!reviewNotesQuill) {
                reviewNotesQuill = initQuillEditor(
                    document.getElementById('reviewNotesEditor'),
                    document.getElementById('reviewNotes'),
                    { placeholder: 'Share your thoughts about the experience...' }
                );
            } else {
                // Re-sync from hidden input (e.g., after draft restore + reset cycle)
                const saved = document.getElementById('reviewNotes').value;
                reviewNotesQuill.clipboard.dangerouslyPasteHTML(saved || '');
            }
        }

        // Update progress indicator
        const stepNumber = stepIndex + 1;
        const totalSteps = REVIEW_STEPS.length;
        const progressPercent = (stepNumber / totalSteps) * 100;

        stepIndicator.textContent = `Step ${stepNumber} of ${totalSteps}`;
        progressBar.style.width = `${progressPercent}%`;
        progressBar.setAttribute('aria-valuenow', progressPercent);

        // Update navigation buttons
        updateNavigationButtons();

        // Focus management
        setTimeout(() => {
            const firstInput = stepElement.querySelector('input:not([type="hidden"]), textarea, select');
            if (firstInput) {
                firstInput.focus();
            }
        }, 100);
    }

    // Update navigation button visibility and state
    function updateNavigationButtons() {
        const step = REVIEW_STEPS[currentStep];
        const isFirstStep = currentStep === 0;
        const isLastStep = currentStep === REVIEW_STEPS.length - 1;
        const isOptionalStep = !step.required;

        // Back button
        backBtn.style.display = isFirstStep ? 'none' : 'inline-block';

        // Skip button
        skipBtn.style.display = isOptionalStep && !isLastStep ? 'inline-block' : 'none';

        // Next button
        nextBtn.style.display = isLastStep ? 'none' : 'inline-block';

        // Submit / save-as-draft buttons
        submitBtn.style.display = isLastStep ? 'inline-block' : 'none';
        saveDraftBtn.style.display = isLastStep ? 'inline-block' : 'none';

        // Validate current step and enable/disable next button
        validateCurrentStep();
    }

    // Review target type (restaurant vs food festival) helpers
    function applyTargetTypeUI() {
        document.getElementById('reviewTargetTypeRestaurant').checked = targetType === 'restaurant';
        document.getElementById('reviewTargetTypeFoodFestival').checked = targetType === 'food_festival';
        document.getElementById('reviewRestaurantTargetContainer').style.display = targetType === 'restaurant' ? 'block' : 'none';
        document.getElementById('reviewFoodFestivalTargetContainer').style.display = targetType === 'food_festival' ? 'block' : 'none';

        document.getElementById('dishesContainer').style.display = targetType === 'food_festival' ? 'none' : 'block';
        document.getElementById('addDishBtn').style.display = targetType === 'food_festival' ? 'none' : 'inline-block';
        document.getElementById('bulkDishDropZoneWrapper').style.display = targetType === 'food_festival' ? 'none' : 'block';
        document.getElementById('festivalGroupsContainer').style.display = targetType === 'food_festival' ? 'block' : 'none';
        document.getElementById('addGroupBtn').style.display = targetType === 'food_festival' ? 'inline-block' : 'none';
    }

    document.getElementById('reviewTargetTypeRestaurant').addEventListener('change', function() {
        if (!this.checked) return;
        targetType = 'restaurant';
        applyTargetTypeUI();
        validateCurrentStep();
    });

    document.getElementById('reviewTargetTypeFoodFestival').addEventListener('change', function() {
        if (!this.checked) return;
        targetType = 'food_festival';
        applyTargetTypeUI();
        validateCurrentStep();
    });

    // Food festival picker helpers
    function switchToNewFoodFestivalMode() {
        foodFestivalMode = 'new';
        document.getElementById('reviewFoodFestivalSearchSection').style.display = 'none';
        document.getElementById('reviewNewFoodFestivalSection').style.display = 'block';
        const typedName = document.getElementById('reviewFoodFestivalName').value.trim();
        const newNameField = document.getElementById('reviewNewFoodFestivalName');
        if (!newNameField.value) newNameField.value = typedName;
        validateCurrentStep();
    }

    function switchToSearchFoodFestivalMode() {
        foodFestivalMode = 'search';
        document.getElementById('reviewNewFoodFestivalSection').style.display = 'none';
        document.getElementById('reviewFoodFestivalSearchSection').style.display = 'block';
        validateCurrentStep();
    }

    function isFoodFestivalSectionValid() {
        if (foodFestivalMode === 'new') {
            return !!document.getElementById('reviewNewFoodFestivalName').value.trim();
        }
        const id = document.getElementById('reviewFoodFestivalId').value;
        const name = document.getElementById('reviewFoodFestivalName').value.trim();
        return !!(id || name);
    }

    function collectFoodFestivalData() {
        if (foodFestivalMode === 'new') {
            return {
                mode: 'new',
                name: document.getElementById('reviewNewFoodFestivalName').value.trim(),
                city: document.getElementById('reviewNewFoodFestivalCity').value.trim(),
                country: document.getElementById('reviewNewFoodFestivalCountry').value.trim(),
                startDate: document.getElementById('reviewNewFoodFestivalStartDate').value,
                endDate: document.getElementById('reviewNewFoodFestivalEndDate').value,
                website: document.getElementById('reviewNewFoodFestivalWebsite').value.trim(),
            };
        }
        return {
            mode: 'search',
            id: document.getElementById('reviewFoodFestivalId').value || null,
            name: document.getElementById('reviewFoodFestivalName').value.trim(),
        };
    }

    document.getElementById('reviewNewFoodFestivalBtn').addEventListener('click', switchToNewFoodFestivalMode);
    document.getElementById('reviewBackToFoodFestivalSearchBtn').addEventListener('click', switchToSearchFoodFestivalMode);
    document.getElementById('reviewNewFoodFestivalName').addEventListener('input', validateCurrentStep);

    wireReviewSearch({
        input: document.getElementById('reviewFoodFestivalName'),
        results: document.getElementById('foodFestivalSearchResults'),
        status: document.getElementById('foodFestivalSearchStatus'),
        url: '/api/food-festivals/search/',
        noun: 'food festival',
        describe: f => ({ location: [f.city, f.country].filter(Boolean).join(', '), count: `${f.review_count} review(s)` }),
        onInput: () => {
            document.getElementById('reviewFoodFestivalId').value = '';
            validateCurrentStep();
        },
        onSelect: festival => {
            document.getElementById('reviewFoodFestivalId').value = festival.id;
            validateCurrentStep();
        }
    });

    // Restaurant picker helpers
    function switchToNewRestaurantMode() {
        restaurantMode = 'new';
        document.getElementById('reviewRestaurantSearchSection').style.display = 'none';
        document.getElementById('reviewNewRestaurantSection').style.display = 'block';
        const typedName = document.getElementById('reviewRestaurantName').value.trim();
        const newNameField = document.getElementById('reviewNewRestaurantName');
        if (!newNameField.value) newNameField.value = typedName;
        FoodTablePlaces.attach(document.getElementById('reviewPlacesSearch'), MAPS_API_KEY, fillTopLevelRestaurantFromPlace);
        validateCurrentStep();
    }

    function switchToSearchRestaurantMode() {
        restaurantMode = 'search';
        document.getElementById('reviewNewRestaurantSection').style.display = 'none';
        document.getElementById('reviewRestaurantSearchSection').style.display = 'block';
        validateCurrentStep();
    }

    function isRestaurantSectionValid() {
        if (restaurantMode === 'new') {
            const name = document.getElementById('reviewNewRestaurantName').value.trim();
            if (!name) return false;
            const isPopUp = document.getElementById('reviewNewIsPopUp').checked;
            if (isPopUp && !document.getElementById('reviewNewWebsite').value.trim()) return false;
            return true;
        }
        const id = document.getElementById('reviewRestaurantId').value;
        const name = document.getElementById('reviewRestaurantName').value.trim();
        return !!(id || name);
    }

    function collectRestaurantData() {
        if (restaurantMode === 'new') {
            return {
                mode: 'new',
                name: document.getElementById('reviewNewRestaurantName').value.trim(),
                isPopUp: document.getElementById('reviewNewIsPopUp').checked,
                website: document.getElementById('reviewNewWebsite').value.trim(),
                address: document.getElementById('reviewAddress').value.trim(),
                city: document.getElementById('reviewCity').value.trim(),
                province: document.getElementById('reviewProvince').value.trim(),
                country: document.getElementById('reviewCountry').value.trim(),
                postalCode: document.getElementById('reviewPostalCode').value.trim(),
                googlePlaceId: document.getElementById('reviewNewPlaceId').value,
                placesSessionUsed: placesSessionUsed,
            };
        }
        return {
            mode: 'search',
            id: document.getElementById('reviewRestaurantId').value || null,
            name: document.getElementById('reviewRestaurantName').value.trim(),
        };
    }

    document.getElementById('reviewNewRestaurantBtn').addEventListener('click', switchToNewRestaurantMode);
    document.getElementById('reviewBackToSearchBtn').addEventListener('click', switchToSearchRestaurantMode);

    document.getElementById('reviewNewIsPopUp').addEventListener('change', function() {
        document.getElementById('reviewNewWebsiteSection').style.display = this.checked ? 'block' : 'none';
        document.getElementById('reviewNewAddressSection').style.display = this.checked ? 'none' : 'block';
        validateCurrentStep();
    });

    document.getElementById('reviewNewRestaurantName').addEventListener('input', validateCurrentStep);
    document.getElementById('reviewNewWebsite').addEventListener('input', validateCurrentStep);

    function fillTopLevelRestaurantFromPlace(place) {
        if (place.name) document.getElementById('reviewNewRestaurantName').value = place.name;
        document.getElementById('reviewAddress').value = place.address;
        document.getElementById('reviewCity').value = place.city;
        document.getElementById('reviewProvince').value = place.province;
        document.getElementById('reviewCountry').value = place.country;
        document.getElementById('reviewPostalCode').value = place.postalCode;
        if (place.placeId) document.getElementById('reviewNewPlaceId').value = place.placeId;
        placesSessionUsed = true;
        validateCurrentStep();
    }

    // Validate current step
    function validateCurrentStep() {
        const step = REVIEW_STEPS[currentStep];
        let isValid = true;

        if (step.required) {
            switch (step.id) {
                case 'basic-info':
                    const visitDate = document.getElementById('reviewVisitDate').value.trim();
                    const partySize = parseInt(document.getElementById('reviewPartySize').value);
                    const dateValidationError = document.getElementById('dateValidationError');

                    const targetValid = targetType === 'food_festival' ? isFoodFestivalSectionValid() : isRestaurantSectionValid();
                    isValid = targetValid && visitDate !== '';

                    // Validate date is not in future
                    if (visitDate) {
                        const selectedDate = new Date(visitDate);
                        const today = new Date();
                        today.setHours(0, 0, 0, 0); // Reset time for date-only comparison
                        if (selectedDate > today) {
                            isValid = false;
                            dateValidationError.style.display = 'block';
                        } else {
                            dateValidationError.style.display = 'none';
                        }
                    } else {
                        dateValidationError.style.display = 'none';
                    }

                    // Validate party size is positive
                    if (partySize < 1 || isNaN(partySize)) {
                        isValid = false;
                    }
                    break;

                case 'rating':
                    // Rating always has a value (slider defaults to 50)
                    isValid = true;
                    break;

                case 'dishes':
                    // Save dishes first to ensure formData is up to date
                    saveDishes();
                    if (targetType === 'food_festival') {
                        isValid = dishes.areGroupsValid();
                    } else {
                        // At least one dish is required
                        isValid = formData.dishes.length > 0;
                    }
                    break;

                case 'confirm':
                    isValid = true;
                    break;
            }
        }

        // Update next button state
        if (nextBtn.style.display !== 'none') {
            nextBtn.disabled = !isValid && step.required;
        }

        return isValid;
    }

    // Save current step data
    function saveCurrentStepData() {
        const step = REVIEW_STEPS[currentStep];
        hasUnsavedChanges = true;
        draftManager.markUnsaved();

        switch (step.id) {
            case 'basic-info':
                formData.basicInfo = {
                    visitDate: document.getElementById('reviewVisitDate').value.trim(),
                    partySize: document.getElementById('reviewPartySize').value,
                    entryTime: document.getElementById('reviewEntryTime').value.trim()
                };
                formData.targetType = targetType;
                if (targetType === 'food_festival') {
                    formData.food_festival = collectFoodFestivalData();
                    formData.restaurant = {};
                } else {
                    formData.restaurant = collectRestaurantData();
                    formData.food_festival = {};
                }
                break;

            case 'rating':
                formData.rating = {
                    overall: document.getElementById('reviewOverallRating').value,
                    title: document.getElementById('reviewTitle').value.trim(),
                    notes: document.getElementById('reviewNotes').value.trim(),
                    ambiance: document.getElementById('reviewAmbiance').value,
                    service: document.getElementById('reviewService').value,
                    images: [...reviewImages]
                };
                break;

            case 'dishes':
                // Dishes are saved in real-time via dish card handlers
                break;
        }
    }

    // Go to next step
    async function goToNextStep() {
        if (currentStep >= REVIEW_STEPS.length - 1) return;

        const step = REVIEW_STEPS[currentStep];

        // Validate if required
        const isValid = validateCurrentStep();

        if (step.required && !isValid) {
            showError('Please fill in all required fields before continuing.');
            return;
        }

        // Save current step data
        saveCurrentStepData();

        // Save draft (create mode only)
        if (!editingReviewId) {
            await draftManager.saveNow(step.id, formData);
        }

        // Clear any errors
        hideError();

        // Move to next step
        currentStep++;

        // If we're moving to the confirm step, populate the summary
        if (REVIEW_STEPS[currentStep].id === 'confirm') {
            renderReviewSummary(formData, { onEdit: goToStep });
        }

        showStep(currentStep);
    }

    // Go to previous step
    async function goToPreviousStep() {
        if (currentStep <= 0) return;

        // Save current step data (don't validate)
        saveCurrentStepData();

        // Save draft (create mode only)
        if (!editingReviewId) {
            await draftManager.saveNow(REVIEW_STEPS[currentStep].id, formData);
        }

        // Clear any errors
        hideError();

        // Move to previous step
        currentStep--;
        showStep(currentStep);
    }

    // Skip step (only for optional steps)
    function skipStep() {
        const step = REVIEW_STEPS[currentStep];
        if (step.required) return;

        // Don't save data for skipped steps
        currentStep++;

        // If we're moving to the confirm step, populate the summary
        if (REVIEW_STEPS[currentStep].id === 'confirm') {
            renderReviewSummary(formData, { onEdit: goToStep });
        }

        showStep(currentStep);
    }

    // Close modal with confirmation
    async function closeModal() {
        if (editingReviewId) {
            if (hasUnsavedChanges && !confirm('Discard your changes to this review?')) {
                return;
            }
            modal.hide();
            resetModal();
            return;
        }

        // Save draft before closing if there are changes
        if (hasUnsavedChanges || draftManager.hasUnsaved()) {
            saveCurrentStepData();
            await draftManager.saveNow(REVIEW_STEPS[currentStep].id, formData);
        }

        if (hasUnsavedChanges) {
            if (confirm('Your draft has been saved. Close the modal?')) {
                modal.hide();
                resetModal();
            }
        } else {
            modal.hide();
            resetModal();
        }
    }

    // Reset modal to initial state
    function resetModal() {
        currentStep = 0;
        formData = emptyFormData();
        hasUnsavedChanges = false;
        editingReviewId = null;
        targetType = 'restaurant';
        restaurantMode = 'search';
        foodFestivalMode = 'search';
        placesSessionUsed = false;
        applyTargetTypeUI();
        resetSubmitButtons();

        document.getElementById('reviewModalLabel').textContent = 'Create New Review';

        // Stop autosave
        draftManager.stopAutosave();

        dishes.clear();

        // Clear all form fields
        document.getElementById('basicInfoForm').reset();
        document.getElementById('ratingForm').reset();
        document.getElementById('reviewNotes').value = '';
        if (reviewNotesQuill) {
            reviewNotesQuill.setContents([]);
        }

        // Reset rating displays
        document.getElementById('ratingValue').textContent = '50';
        document.getElementById('ambianceValue').textContent = '50';
        document.getElementById('serviceValue').textContent = '50';

        // Clear review images
        reviewImages = [];
        const previewsDiv = document.getElementById('reviewImagePreviews');
        if (previewsDiv) previewsDiv.innerHTML = '';

        // Reset title character count
        document.getElementById('titleCharCount').textContent = '0';

        // Reset restaurant picker to search mode
        document.getElementById('restaurantSearchResults').style.display = 'none';
        document.getElementById('restaurantSearchResults').innerHTML = '';
        document.getElementById('restaurantSearchStatus').textContent = '';
        document.getElementById('reviewNewRestaurantSection').style.display = 'none';
        document.getElementById('reviewRestaurantSearchSection').style.display = 'block';
        document.getElementById('reviewNewWebsiteSection').style.display = 'none';
        document.getElementById('reviewNewAddressSection').style.display = 'block';

        // Reset food festival picker to search mode
        document.getElementById('foodFestivalSearchResults').style.display = 'none';
        document.getElementById('foodFestivalSearchResults').innerHTML = '';
        document.getElementById('foodFestivalSearchStatus').textContent = '';
        document.getElementById('reviewNewFoodFestivalSection').style.display = 'none';
        document.getElementById('reviewFoodFestivalSearchSection').style.display = 'block';

        hideError();
    }

    // Navigate to a specific step
    async function goToStep(stepIndex) {
        if (stepIndex < 0 || stepIndex >= REVIEW_STEPS.length) return;

        // Save current step data
        saveCurrentStepData();

        // Save draft (create mode only)
        if (!editingReviewId) {
            await draftManager.saveNow(REVIEW_STEPS[currentStep].id, formData);
        }

        // Update current step
        currentStep = stepIndex;

        // Show the step
        showStep(currentStep);
    }

    // Reset the submit / save-as-draft buttons back to their default enabled labels
    function resetSubmitButtons() {
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<i class="bi bi-check-circle"></i> Submit Review';
        saveDraftBtn.disabled = false;
        saveDraftBtn.innerHTML = '<i class="bi bi-file-earmark"></i> Save as Draft';
    }

    // Submit review. When saveAsDraft is true, the review is persisted with is_draft=true
    // instead of being finalized.
    async function submitReview(saveAsDraft = false) {
        // Save final step data
        saveCurrentStepData();

        // IMPORTANT: Re-save dishes to ensure encyclopedia links are captured
        saveDishes();

        const isEdit = !!editingReviewId;
        const clickedBtn = saveAsDraft ? saveDraftBtn : submitBtn;

        // Disable both buttons while the request is in flight
        submitBtn.disabled = true;
        saveDraftBtn.disabled = true;
        clickedBtn.innerHTML = `<span class="spinner-border spinner-border-sm me-2"></span>${isEdit ? 'Saving...' : 'Submitting...'}`;

        try {
            // Prepare data for submission
            const submissionData = {
                basicInfo: formData.basicInfo,
                targetType: formData.targetType || 'restaurant',
                restaurant: formData.restaurant,
                food_festival: formData.food_festival,
                rating: formData.rating,
                dishes: formData.dishes,
                is_draft: saveAsDraft
            };
            if (!isEdit) {
                submissionData.draft_id = draftManager.getDraftId();
            }

            const url = isEdit ? `/api/reviews/${editingReviewId}/update/` : '/api/reviews/create/';
            const method = isEdit ? 'PATCH' : 'POST';

            const response = await fetch(url, {
                method: method,
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCsrfToken()
                },
                body: JSON.stringify(submissionData)
            });

            const result = await response.json();

            if (result.success) {
                // Success! Reset draft manager (create mode only)
                if (!isEdit) draftManager.reset();

                const actionWord = saveAsDraft ? 'saved as draft' : (isEdit ? 'updated' : 'submitted');
                const toastMsg = result.image_warnings
                    ? `Review ${actionWord}, but some images failed to upload: ${result.image_warnings.join('; ')}`
                    : `Review ${actionWord} successfully!`;
                showToast('Success', toastMsg, 'success');

                // Close modal
                modal.hide();
                resetModal();

                // Redirect to review detail page
                if (result.review_url && !stayOnPageAfterSave) {
                    setTimeout(() => {
                        window.location.href = result.review_url;
                    }, 500);
                } else {
                    // Reload page to show new review
                    setTimeout(() => {
                        window.location.reload();
                    }, 500);
                }
            } else {
                // Handle errors
                if (result.errors) {
                    // Validation errors - show them
                    let errorMessages = [];
                    for (const [field, message] of Object.entries(result.errors)) {
                        errorMessages.push(message);
                    }
                    showError(errorMessages.join('\n'));
                } else {
                    showError(result.error || `Failed to ${isEdit ? 'update' : 'submit'} review. Please try again.`);
                }

                // Re-enable buttons
                resetSubmitButtons();
            }
        } catch (error) {
            console.error('Error submitting review:', error);
            showError('Network error. Please check your connection and try again.');

            // Re-enable buttons
            resetSubmitButtons();
        }
    }

    // Error handling
    function showError(message) {
        errorDiv.textContent = message;
        errorDiv.style.whiteSpace = 'pre-line'; // may list several problems, one per line
        errorDiv.style.display = 'block';
        errorDiv.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    function hideError() {
        errorDiv.style.display = 'none';
        errorDiv.textContent = '';
    }

    // Event listeners - Navigation buttons
    nextBtn.addEventListener('click', goToNextStep);
    backBtn.addEventListener('click', goToPreviousStep);
    skipBtn.addEventListener('click', skipStep);
    cancelBtn.addEventListener('click', closeModal);
    submitBtn.addEventListener('click', () => submitReview(false));
    saveDraftBtn.addEventListener('click', () => submitReview(true));

    // Modal close event
    modalElement.addEventListener('hidden.bs.modal', function() {
        resetModal();
    });

    // Keyboard shortcuts
    modalElement.addEventListener('keydown', function(e) {
        if (e.key === 'Escape') {
            closeModal();
        } else if (e.key === 'Enter' && e.ctrlKey) {
            // Ctrl+Enter to advance
            if (nextBtn.style.display !== 'none' && !nextBtn.disabled) {
                goToNextStep();
            } else if (submitBtn.style.display !== 'none' && !submitBtn.disabled) {
                submitReview();
            }
        }
    });

    // Rating sliders - Update display values
    document.getElementById('reviewOverallRating').addEventListener('input', function() {
        document.getElementById('ratingValue').textContent = this.value;
        validateCurrentStep();
    });

    document.getElementById('reviewAmbiance').addEventListener('input', function() {
        document.getElementById('ambianceValue').textContent = this.value;
    });

    document.getElementById('reviewService').addEventListener('input', function() {
        document.getElementById('serviceValue').textContent = this.value;
    });

    // Form input validation listeners
    document.getElementById('reviewVisitDate').addEventListener('input', validateCurrentStep);
    document.getElementById('reviewPartySize').addEventListener('input', validateCurrentStep);

    // Title character counter
    document.getElementById('reviewTitle').addEventListener('input', function() {
        const charCount = this.value.length;
        document.getElementById('titleCharCount').textContent = charCount;
    });

    wireRestaurantSearch({
        input: document.getElementById('reviewRestaurantName'),
        results: document.getElementById('restaurantSearchResults'),
        status: document.getElementById('restaurantSearchStatus'),
        onInput: () => {
            document.getElementById('reviewRestaurantId').value = '';
            validateCurrentStep();
        },
        onSelect: restaurant => {
            document.getElementById('reviewRestaurantId').value = restaurant.id;
            validateCurrentStep();
        }
    });

    // Review-level photos
    const reviewImageDropZone = document.getElementById('reviewImageDropZone');
    const reviewImageInput = document.getElementById('reviewImageInput');
    reviewImageDropZone.addEventListener('click', () => reviewImageInput.click());
    wireImageDropZone(reviewImageDropZone, reviewImageInput, files => files.forEach(file => {
        readReviewImage(file, {
            showError,
            hideError,
            onLoad: image => {
                reviewImages.push(image);
                renderReviewImagePreviews();
                saveCurrentStepData();
            }
        });
    }));

    function renderReviewImagePreviews() {
        renderImagePreviews(document.getElementById('reviewImagePreviews'), reviewImages, function(idx) {
            reviewImages.splice(idx, 1);
            renderReviewImagePreviews();
            saveCurrentStepData();
        });
    }

    function saveDishes() {
        formData.dishes = dishes.collect(targetType === 'food_festival');
        hasUnsavedChanges = true;
        draftManager.markUnsaved();
    }

    const aiRewriteBtn = document.getElementById('aiRewriteBtn');
    aiRewriteBtn.addEventListener('click', () => openAiRewrite(reviewNotesQuill, aiRewriteBtn));
});
