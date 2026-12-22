// The review modal's dishes step: dish cards, and the restaurant groups that hold them
// in food festival reviews.
//   onChange:  called whenever the entered dishes change (read them with collect())
//   validate:  re-checks whether the step can be left
function createReviewDishes({ onChange: saveDishes, validate: validateCurrentStep, showError, hideError, openAiRewrite, mapsApiKey }) {
    // Dish management
    let dishCounter = 0;
    let groupCounter = 0;

    document.getElementById('addDishBtn').addEventListener('click', function() {
        addDish();
    });

    document.getElementById('addGroupBtn').addEventListener('click', function() {
        addRestaurantGroup();
    });

    function addDish(dishData = null, containerEl = null) {
        containerEl = containerEl || document.getElementById('dishesContainer');
        dishCounter++;

        const template = document.getElementById('dishFormTemplate');
        const dishCard = template.cloneNode(true);
        dishCard.style.display = 'block';
        dishCard.id = `dish-${dishCounter}`;
        dishCard.dataset.dishId = dishCounter;
        dishCard.dataset.encyclopediaIds = '[]'; // Store encyclopedia IDs as JSON
        dishCard._dishImages = []; // {id, src, filename} entries; id is null for newly-added images

        // Pre-fill data if provided
        if (dishData) {
            dishCard.querySelector('.dish-name').value = dishData.name || '';
            dishCard.querySelector('.dish-rating').value = dishData.rating || 50;
            dishCard.querySelector('.dish-rating-value').textContent = dishData.rating || 50;
            dishCard.querySelector('.dish-notes').value = dishData.notes || '';
            if (dishData.cost) dishCard.querySelector('.dish-cost').value = dishData.cost;

            // Track the server-side ReviewDish id (edit mode only) so saves reconcile in place
            if (dishData.id) {
                dishCard.dataset.reviewDishId = dishData.id;
            }

            // Pre-fill encyclopedia links if provided
            if (dishData.encyclopedia_ids && dishData.encyclopedia_ids.length > 0) {
                dishCard.dataset.encyclopediaIds = JSON.stringify(dishData.encyclopedia_ids);
            }

            // Pre-fill images if provided (edit mode sends [{id, src}, ...]; drafts never include dish images)
            const providedImages = dishData.images || (dishData.image ? [dishData.image] : []);
            dishCard._dishImages = providedImages.map(
                img => (typeof img === 'string' ? { id: null, src: img } : img)
            );
        }

        // Add to container
        containerEl.appendChild(dishCard);

        // Initialize Quill for dish notes after appending to DOM
        const dishNotesQuill = initQuillEditor(
            dishCard.querySelector('.dish-notes-editor'),
            dishCard.querySelector('.dish-notes'),
            { placeholder: 'Optional notes about this dish...', onChange: saveDishes }
        );

        // Wire AI rewrite button for this dish's notes
        const dishRewriteBtn = dishCard.querySelector('.dish-ai-rewrite-btn');
        if (dishRewriteBtn) {
            dishRewriteBtn.addEventListener('click', function() {
                openAiRewrite(dishNotesQuill, dishRewriteBtn);
            });
        }

        // Attach event listeners
        const ratingSlider = dishCard.querySelector('.dish-rating');
        const ratingValue = dishCard.querySelector('.dish-rating-value');

        ratingSlider.addEventListener('input', function() {
            ratingValue.textContent = this.value;
            saveDishes();
        });

        dishCard.querySelector('.dish-name').addEventListener('input', function() {
            saveDishes();
            validateCurrentStep();
        });

        dishCard.querySelector('.dish-notes').addEventListener('input', function() {
            saveDishes();
        });

        dishCard.querySelector('.dish-cost').addEventListener('input', function() {
            saveDishes();
        });

        dishCard.querySelector('.remove-dish-btn').addEventListener('click', function() {
            const name = dishCard.querySelector('.dish-name').value.trim();
            const notes = dishCard.querySelector('.dish-notes').value.trim();
            const hasImage = dishCard._dishImages && dishCard._dishImages.length > 0;
            const hasData = name !== '' || notes !== '' || hasImage;

            if (hasData && !confirm('Remove this dish? All data for this dish will be lost.')) {
                return;
            }

            const parentContainer = dishCard.parentElement;
            dishCard.remove();
            updateDishNumbers(parentContainer);
            saveDishes();
            validateCurrentStep();
        });

        // Encyclopedia link button
        dishCard.querySelector('.link-encyclopedia-btn').addEventListener('click', function() {
            openEncyclopediaSearch(dishCard);
        });

        // Reorder buttons
        dishCard.querySelector('.move-up-btn').addEventListener('click', function() {
            moveDishUp(dishCard);
        });

        dishCard.querySelector('.move-down-btn').addEventListener('click', function() {
            moveDishDown(dishCard);
        });

        wireImageDropZone(
            dishCard.querySelector('.dish-image-drop-zone'),
            dishCard.querySelector('.dish-image'),
            files => files.forEach(file => addImage(file, dishCard))
        );

        // Update dish numbers after adding to container
        updateDishNumbers(containerEl);

        // Render pre-filled images and encyclopedia chips
        renderDishImagePreviews(dishCard);
        renderEncyclopediaChips(dishCard);

        // Save dishes and validate
        saveDishes();
        validateCurrentStep();

        // Focus on name field only if this is a new dish (not being restored)
        if (!dishData) {
            setTimeout(() => {
                dishCard.querySelector('.dish-name').focus();
            }, 100);
        }

        return dishCard;
    }

    function addImage(file, dishCard) {
        readReviewImage(file, {
            showError,
            hideError,
            onLoad: image => {
                dishCard._dishImages.push(image);
                renderDishImagePreviews(dishCard);
                saveDishes();
            }
        });
    }

    function renderDishImagePreviews(dishCard) {
        renderImagePreviews(dishCard.querySelector('.dish-image-previews'), dishCard._dishImages, function(idx) {
            dishCard._dishImages.splice(idx, 1);
            renderDishImagePreviews(dishCard);
            saveDishes();
        });
    }

    // Each dropped/selected photo becomes its own new dish, with that photo attached.
    function handleBulkDishFiles(files) {
        const statusDiv = document.getElementById('bulkDishDropStatus');
        const skipped = [];
        const containerEl = document.getElementById('dishesContainer');
        let addedCount = 0;

        files.forEach(file => {
            const problem = reviewImageProblem(file);
            if (problem) {
                skipped.push(`${file.name} (${problem === 'type' ? 'unsupported file type' : 'too large, max 10MB'})`);
                return;
            }
            const dishCard = addDish(null, containerEl);
            addImage(file, dishCard);
            addedCount++;
        });

        if (!statusDiv) return;

        if (addedCount === 0 && skipped.length === 0) {
            statusDiv.style.display = 'none';
            return;
        }

        statusDiv.style.display = 'block';
        if (skipped.length > 0) {
            statusDiv.className = 'form-text mt-1 text-danger';
            const addedMsg = addedCount > 0 ? `Added ${addedCount} dish(es). ` : '';
            statusDiv.textContent = `${addedMsg}Skipped: ${skipped.join(', ')}`;
        } else {
            statusDiv.className = 'form-text mt-1 text-success';
            statusDiv.textContent = `Added ${addedCount} dish(es) from photos.`;
        }
    }

    function updateDishNumbers(containerEl) {
        const dishCards = containerEl.querySelectorAll('.dish-card');
        dishCards.forEach((card, index) => {
            card.querySelector('.dish-number').textContent = index + 1;
        });
    }

    function moveDishUp(dishCard) {
        const prevCard = dishCard.previousElementSibling;
        if (prevCard && prevCard.id !== 'dishFormTemplate') {
            dishCard.parentNode.insertBefore(dishCard, prevCard);
            updateDishNumbers(dishCard.parentNode);
            saveDishes();
        }
    }

    function moveDishDown(dishCard) {
        const nextCard = dishCard.nextElementSibling;
        if (nextCard) {
            dishCard.parentNode.insertBefore(nextCard, dishCard);
            updateDishNumbers(dishCard.parentNode);
            saveDishes();
        }
    }

    function updateGroupNumbers() {
        document.querySelectorAll('.restaurant-group-card').forEach((card, index) => {
            card.querySelector('.group-number').textContent = index + 1;
        });
    }

    // Groups the flat formData.dishes array (each dish carries its own restaurant payload)
    // into restaurant groups for restoring the grouped UI from a draft or an edit load.
    function groupDishesByRestaurant(dishes) {
        const groups = [];
        const indexByKey = new Map();
        dishes.forEach(dish => {
            const r = dish.restaurant || { mode: 'search', id: null, name: '' };
            const key = r.mode === 'new'
                ? `new:${r.name}|${r.address}|${r.city}`
                : `search:${r.id || r.name}`;
            if (!indexByKey.has(key)) {
                indexByKey.set(key, groups.length);
                groups.push({ restaurant: r, dishes: [] });
            }
            groups[indexByKey.get(key)].dishes.push(dish);
        });
        return groups;
    }

    // Reads the restaurant payload currently set on a restaurant group card (the inner
    // .restaurant-group-card element; its mode/session state live on the outer wrapper).
    function collectGroupRestaurantData(group) {
        const wrapper = group.parentElement;
        const mode = wrapper.dataset.restaurantMode || 'search';
        if (mode === 'new') {
            return {
                mode: 'new',
                name: group.querySelector('.group-new-restaurant-name').value.trim(),
                isPopUp: group.querySelector('.group-new-restaurant-is-pop-up').checked,
                website: group.querySelector('.group-new-restaurant-website').value.trim(),
                address: group.querySelector('.group-new-restaurant-address').value.trim(),
                city: group.querySelector('.group-new-restaurant-city').value.trim(),
                province: group.querySelector('.group-new-restaurant-province').value.trim(),
                country: group.querySelector('.group-new-restaurant-country').value.trim(),
                postalCode: group.querySelector('.group-new-restaurant-postal-code').value.trim(),
                googlePlaceId: group.querySelector('.group-new-restaurant-place-id').value,
                placesSessionUsed: wrapper.dataset.placesSessionUsed === 'true',
            };
        }
        return {
            mode: 'search',
            id: group.querySelector('.group-restaurant-id').value || null,
            name: group.querySelector('.group-restaurant-name').value.trim(),
        };
    }

    // Wires a restaurant group card's own restaurant picker: search existing restaurants, or
    // switch to a "new restaurant" sub-form with Google Places autocomplete. One restaurant
    // selection here applies to every dish added under this group.
    function wireGroupRestaurantPicker(groupCard, restaurantData) {
        const group = groupCard.querySelector('.restaurant-group-card');
        groupCard.dataset.restaurantMode = 'search';
        const nameInput = group.querySelector('.group-restaurant-name');
        const idInput = group.querySelector('.group-restaurant-id');
        const results = group.querySelector('.group-restaurant-results');
        const status = group.querySelector('.group-restaurant-status');
        const searchSection = group.querySelector('.group-restaurant-search-section');
        const newSection = group.querySelector('.group-new-restaurant-section');
        const newName = group.querySelector('.group-new-restaurant-name');
        const newIsPopUp = group.querySelector('.group-new-restaurant-is-pop-up');
        const newWebsite = group.querySelector('.group-new-restaurant-website');
        const newWebsiteSection = group.querySelector('.group-new-restaurant-website-section');
        const newAddressSection = group.querySelector('.group-new-restaurant-address-section');
        const newAddress = group.querySelector('.group-new-restaurant-address');
        const newCity = group.querySelector('.group-new-restaurant-city');
        const newProvince = group.querySelector('.group-new-restaurant-province');
        const newCountry = group.querySelector('.group-new-restaurant-country');
        const newPostalCode = group.querySelector('.group-new-restaurant-postal-code');
        const newPlaceId = group.querySelector('.group-new-restaurant-place-id');
        const placesSearch = group.querySelector('.group-places-search');

        function switchToNew() {
            groupCard.dataset.restaurantMode = 'new';
            searchSection.style.display = 'none';
            newSection.style.display = 'block';
            const typedName = nameInput.value.trim();
            if (!newName.value) newName.value = typedName;
            if (placesSearch) {
                FoodTablePlaces.attach(placesSearch, mapsApiKey, function(place) {
                    if (place.name) newName.value = place.name;
                    newAddress.value = place.address;
                    newCity.value = place.city;
                    newProvince.value = place.province;
                    newCountry.value = place.country;
                    newPostalCode.value = place.postalCode;
                    if (place.placeId) newPlaceId.value = place.placeId;
                    groupCard.dataset.placesSessionUsed = 'true';
                    saveDishes();
                    validateCurrentStep();
                });
            }
            saveDishes();
            validateCurrentStep();
        }

        function switchToSearch() {
            groupCard.dataset.restaurantMode = 'search';
            newSection.style.display = 'none';
            searchSection.style.display = 'block';
            saveDishes();
            validateCurrentStep();
        }

        group.querySelector('.group-new-restaurant-btn').addEventListener('click', switchToNew);
        group.querySelector('.group-back-to-restaurant-search-btn').addEventListener('click', switchToSearch);

        newIsPopUp.addEventListener('change', function() {
            newWebsiteSection.style.display = this.checked ? 'block' : 'none';
            newAddressSection.style.display = this.checked ? 'none' : 'block';
            saveDishes();
            validateCurrentStep();
        });

        newName.addEventListener('input', function() {
            saveDishes();
            validateCurrentStep();
        });
        newWebsite.addEventListener('input', function() {
            saveDishes();
            validateCurrentStep();
        });
        [newAddress, newCity, newProvince, newCountry, newPostalCode].forEach(el => {
            el.addEventListener('input', saveDishes);
        });

        wireRestaurantSearch({
            input: nameInput,
            results,
            status,
            onInput: () => {
                idInput.value = '';
                saveDishes();
                validateCurrentStep();
            },
            onSelect: restaurant => {
                idInput.value = restaurant.id;
                saveDishes();
                validateCurrentStep();
            }
        });

        if (restaurantData) {
            if (restaurantData.mode === 'new') {
                switchToNew();
                newName.value = restaurantData.name || '';
                newIsPopUp.checked = !!restaurantData.isPopUp;
                newWebsite.value = restaurantData.website || '';
                newAddress.value = restaurantData.address || '';
                newCity.value = restaurantData.city || '';
                newProvince.value = restaurantData.province || '';
                newCountry.value = restaurantData.country || '';
                newPostalCode.value = restaurantData.postalCode || '';
                newPlaceId.value = restaurantData.googlePlaceId || '';
                newWebsiteSection.style.display = restaurantData.isPopUp ? 'block' : 'none';
                newAddressSection.style.display = restaurantData.isPopUp ? 'none' : 'block';
            } else {
                switchToSearch();
                nameInput.value = restaurantData.name || '';
                idInput.value = restaurantData.id || '';
            }
        }
    }

    function addRestaurantGroup(restaurantData = null, dishesData = []) {
        groupCounter++;

        const template = document.getElementById('restaurantGroupTemplate');
        const groupCard = template.cloneNode(true);
        groupCard.style.display = 'block';
        groupCard.id = `group-${groupCounter}`;
        groupCard.dataset.groupId = groupCounter;

        document.getElementById('festivalGroupsContainer').appendChild(groupCard);

        wireGroupRestaurantPicker(groupCard, restaurantData);

        const groupDishesContainer = groupCard.querySelector('.group-dishes-container');
        groupCard.querySelector('.add-group-dish-btn').addEventListener('click', function() {
            addDish(null, groupDishesContainer);
        });

        groupCard.querySelector('.remove-group-btn').addEventListener('click', function() {
            const hasDishes = groupDishesContainer.querySelectorAll('.dish-card').length > 0;
            if (hasDishes && !confirm('Remove this restaurant and all its dishes from the review?')) {
                return;
            }
            groupCard.remove();
            updateGroupNumbers();
            saveDishes();
            validateCurrentStep();
        });

        dishesData.forEach(d => addDish(d, groupDishesContainer));

        updateGroupNumbers();
        saveDishes();
        validateCurrentStep();

        return groupCard;
    }

    // Validates a restaurant payload (top-level, or a food-festival dish group's), same rules throughout
    function isDishRestaurantValid(r) {
        if (!r) return false;
        if (r.mode === 'new') {
            if (!r.name) return false;
            if (r.isPopUp && !r.website) return false;
            return true;
        }
        return !!(r.id || r.name);
    }

    // Every restaurant group needs a restaurant and at least one dish
    function areGroupsValid() {
        const groups = Array.from(document.querySelectorAll('.restaurant-group-card')).filter(
            g => g.parentElement.style.display !== 'none'
        );
        return groups.length > 0 && groups.every(g => (
            isDishRestaurantValid(collectGroupRestaurantData(g))
            && g.querySelectorAll('.group-dishes-container .dish-card').length > 0
        ));
    }

    // Reads one dish card's own fields (name, rating, notes, cost, image, encyclopedia links).
    // Restaurant is not part of a dish card anymore for food-festival reviews — it lives on
    // the dish's parent restaurant group and is attached by the caller. Returns null if unnamed.
    function extractDishFields(card) {
        const name = card.querySelector('.dish-name').value.trim();
        if (!name) return null;

        const rating = card.querySelector('.dish-rating').value;
        const notes = card.querySelector('.dish-notes').value.trim();
        const cost = card.querySelector('.dish-cost').value.trim() || null;
        // Read tracking data from the parent element (the wrapper div where it's actually stored)
        const wrapper = card.parentElement;
        const encyclopediaIds = JSON.parse(wrapper.dataset.encyclopediaIds || '[]');
        const reviewDishId = wrapper.dataset.reviewDishId
            ? parseInt(wrapper.dataset.reviewDishId, 10)
            : undefined;

        return {
            id: reviewDishId,
            name,
            rating,
            notes,
            cost,
            images: [...(wrapper._dishImages || [])],
            encyclopedia_ids: encyclopediaIds
        };
    }

    // The dishes currently entered, in order. By restaurant group for food festivals.
    function collect(isFoodFestival) {
        const dishes = [];

        if (isFoodFestival) {
            document.querySelectorAll('.restaurant-group-card').forEach(group => {
                if (group.parentElement.style.display === 'none') return;
                const restaurantData = collectGroupRestaurantData(group);
                group.querySelectorAll('.group-dishes-container .dish-card').forEach(card => {
                    const dish = extractDishFields(card);
                    if (dish) {
                        dish.restaurant = restaurantData;
                        dishes.push(dish);
                    }
                });
            });
        } else {
            document.querySelectorAll('#dishesContainer .dish-card').forEach(card => {
                const dish = extractDishFields(card);
                if (dish) dishes.push(dish);
            });
        }

        return dishes;
    }

    function openEncyclopediaSearch(dishCard) {
        const dishName = dishCard.querySelector('.dish-name').value.trim();
        EncyclopediaEntryModal.pick({
            title: 'Link Dish to Encyclopedia Entry',
            label: dishName ? 'Search for dish:' : 'Search for an entry',
            subject: dishName,
            suggestFor: dishName,
            prefillName: dishName,
            onPicked: entry => addEncyclopediaLink(dishCard, entry.id, entry.name, entry.slug)
        });
    }

    function addEncyclopediaLink(dishCard, entryId, entryName, entrySlug) {
        // Only allow one encyclopedia link per dish - replace existing if any
        const newLink = {
            id: entryId,
            name: entryName,
            slug: entrySlug
        };

        // Update dataset with single entry (replaces any existing)
        dishCard.dataset.encyclopediaIds = JSON.stringify([newLink]);

        // Render chips
        renderEncyclopediaChips(dishCard);

        // Save dishes
        saveDishes();
    }

    function removeEncyclopediaLink(dishCard) {
        // Clear the encyclopedia link
        dishCard.dataset.encyclopediaIds = JSON.stringify([]);

        // Render chips (will update button text too)
        renderEncyclopediaChips(dishCard);

        // Save dishes
        saveDishes();
    }

    function renderEncyclopediaChips(dishCard) {
        const chipsContainer = dishCard.querySelector('.encyclopedia-chips');
        const chipsDiv = chipsContainer.querySelector('.d-flex');
        const linkButton = dishCard.querySelector('.link-encyclopedia-btn');
        const encyclopediaIds = JSON.parse(dishCard.dataset.encyclopediaIds || '[]');

        if (encyclopediaIds.length === 0) {
            chipsContainer.style.display = 'none';
            linkButton.innerHTML = '<i class="bi bi-book"></i> Link to Encyclopedia';
            return;
        }

        // Show the linked entry
        chipsContainer.style.display = 'block';
        const link = encyclopediaIds[0]; // Only one link allowed
        chipsDiv.innerHTML = `
            <span class="badge bg-primary d-flex align-items-center gap-1" style="font-size: 0.85rem; padding: 0.4rem 0.6rem;">
                <i class="bi bi-book"></i>
                ${escapeHtml(link.name)}
                <button type="button" class="btn-close btn-close-white"
                        data-remove-encyclopedia-id="${link.id}"
                        style="font-size: 0.5rem;"
                        aria-label="Remove"></button>
            </span>
        `;

        // Update button text to indicate a link exists
        linkButton.innerHTML = '<i class="bi bi-arrow-repeat"></i> Change Encyclopedia Link';

        // Add click handler to remove button
        const removeBtn = chipsDiv.querySelector('[data-remove-encyclopedia-id]');
        if (removeBtn) {
            removeBtn.addEventListener('click', () => removeEncyclopediaLink(dishCard));
        }
    }

    const bulkDropZone = document.getElementById('bulkDishDropZone');
    const bulkInput = document.getElementById('bulkDishImageInput');
    bulkDropZone.addEventListener('click', () => bulkInput.click());
    wireImageDropZone(bulkDropZone, bulkInput, handleBulkDishFiles);

    function clear() {
        dishCounter = 0;
        groupCounter = 0;
        document.getElementById('dishesContainer').innerHTML = '';
        document.getElementById('festivalGroupsContainer').innerHTML = '';
    }

    // Fills the step from saved dishes
    function load(dishes, isFoodFestival) {
        if (isFoodFestival) {
            groupDishesByRestaurant(dishes).forEach(group => addRestaurantGroup(group.restaurant, group.dishes));
        } else {
            dishes.forEach(dish => addDish(dish));
        }
    }

    return { load, clear, collect, areGroupsValid };
}
