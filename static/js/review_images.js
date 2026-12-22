// Photo helpers for the review modal: validation, drop zones and thumbnails.
// Images are {id, src, filename} objects; id is null until they have been uploaded.

const REVIEW_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const REVIEW_IMAGE_MAX_SIZE = 10 * 1024 * 1024; // 10MB

// Returns 'type' or 'size' if the file can't be used, otherwise null.
function reviewImageProblem(file) {
    if (!REVIEW_IMAGE_TYPES.includes(file.type)) return 'type';
    return file.size > REVIEW_IMAGE_MAX_SIZE ? 'size' : null;
}

// Reads a photo and passes it to onLoad. Problems go to showError; hideError clears old ones.
function readReviewImage(file, { onLoad, showError, hideError }) {
    const problem = reviewImageProblem(file);
    if (problem) {
        showError(problem === 'type'
            ? 'Invalid file type. Please select a JPEG, PNG, or WebP image.'
            : 'File is too large. Maximum size is 10MB.');
        return;
    }
    hideError();
    const reader = new FileReader();
    reader.onload = e => onLoad({ id: null, src: e.target.result, filename: file.name });
    reader.readAsDataURL(file);
}

// Sends files dropped on zone, or chosen with input, to onFiles as an array.
function wireImageDropZone(zone, input, onFiles) {
    input.addEventListener('change', function() {
        onFiles(Array.from(this.files));
        this.value = '';
    });
    zone.addEventListener('dragover', function(e) {
        e.preventDefault();
        e.stopPropagation();
        zone.classList.add('drag-over');
    });
    zone.addEventListener('dragleave', function(e) {
        e.preventDefault();
        e.stopPropagation();
        zone.classList.remove('drag-over');
    });
    zone.addEventListener('drop', function(e) {
        e.preventDefault();
        e.stopPropagation();
        zone.classList.remove('drag-over');
        onFiles(Array.from(e.dataTransfer.files));
    });
}

// Renders a row of removable image thumbnails into container from a list of
// {id, src} objects (or plain data-URL strings). onRemove(idx) is called when
// a thumbnail's remove button is clicked. Shared by review-level and dish-level photos.
function renderImagePreviews(container, images, onRemove) {
    if (!container) return;
    container.innerHTML = '';
    images.forEach((item, idx) => {
        const src = typeof item === 'string' ? item : item.src;

        const wrapper = document.createElement('div');
        wrapper.className = 'position-relative';
        wrapper.style.cssText = 'width: 80px; height: 80px;';

        const img = document.createElement('img');
        img.src = src;
        img.className = 'img-thumbnail';
        img.style.cssText = 'width: 80px; height: 80px; object-fit: cover; cursor: zoom-in;';
        img.title = 'Click to enlarge';
        img.addEventListener('click', function() {
            openImagePreview(images, idx);
        });

        const removeBtn = document.createElement('button');
        removeBtn.type = 'button';
        removeBtn.className = 'btn btn-danger btn-sm position-absolute top-0 end-0 p-0';
        removeBtn.style.cssText = 'width: 20px; height: 20px; font-size: 10px; line-height: 1;';
        removeBtn.innerHTML = '&times;';
        removeBtn.addEventListener('click', function() {
            onRemove(idx);
        });

        wrapper.appendChild(img);
        wrapper.appendChild(removeBtn);
        container.appendChild(wrapper);
    });
}

// Opens the shared lightbox (components/lightbox_modal.html) over a list of
// {id, src} objects or data-URL strings, starting at startIndex.
function openImagePreview(images, startIndex) {
    if (typeof window.openImageLightbox !== 'function') return;
    const gallery = images.map(item => ({ url: typeof item === 'string' ? item : item.src, caption: '' }));
    window.openImageLightbox(gallery, startIndex);
}
