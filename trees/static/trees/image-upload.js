(() => {
    const MAX_REQUEST_BYTES = 3.5 * 1024 * 1024;
    const MAX_IMAGE_EDGE = 2048;
    const processingForms = new WeakSet();
    const preparedForms = new WeakSet();

    const isImage = (file) => file.type.startsWith('image/')
        || /\.(avif|bmp|gif|jpe?g|png|tiff?|webp)$/i.test(file.name);

    const loadImage = async (file) => {
        if (typeof createImageBitmap === 'function') {
            try {
                const image = await createImageBitmap(file);
                return {
                    image,
                    width: image.width,
                    height: image.height,
                    close: () => image.close(),
                };
            } catch {
                throw new Error('The browser could not decode this image.');
            }
        }

        const url = URL.createObjectURL(file);
        const image = new Image();
        image.src = url;
        try {
            await image.decode();
        } catch (error) {
            URL.revokeObjectURL(url);
            throw error;
        }
        return {
            image,
            width: image.naturalWidth,
            height: image.naturalHeight,
            close: () => URL.revokeObjectURL(url),
        };
    };

    const canvasBlob = (canvas, quality) => new Promise((resolve, reject) => {
        canvas.toBlob((blob) => {
            if (blob) resolve(blob);
            else reject(new Error('The browser could not encode this image.'));
        }, 'image/webp', quality);
    });

    const compressImage = async (file, maxBytes) => {
        if (file.type === 'image/gif' || /\.gif$/i.test(file.name)) {
            throw new Error('Animated images cannot be compressed safely.');
        }
        const source = await loadImage(file);
        try {
            const initialScale = Math.min(
                1,
                MAX_IMAGE_EDGE / Math.max(source.width, source.height),
            );
            const canvas = document.createElement('canvas');
            const context = canvas.getContext('2d');
            if (!context) throw new Error('The browser could not prepare this image.');

            for (const scale of [1, 0.82, 0.67, 0.55, 0.45, 0.35]) {
                canvas.width = Math.max(1, Math.round(source.width * initialScale * scale));
                canvas.height = Math.max(1, Math.round(source.height * initialScale * scale));
                context.clearRect(0, 0, canvas.width, canvas.height);
                context.drawImage(source.image, 0, 0, canvas.width, canvas.height);

                for (const quality of [0.84, 0.74, 0.64, 0.54]) {
                    const blob = await canvasBlob(canvas, quality);
                    if (blob.size <= maxBytes) {
                        const extension = {
                            'image/jpeg': 'jpg',
                            'image/png': 'png',
                            'image/webp': 'webp',
                        }[blob.type] || 'webp';
                        const basename = file.name.replace(/\.[^.]+$/, '');
                        return new File(
                            [blob],
                            `${basename}.${extension}`,
                            { type: blob.type || 'image/webp', lastModified: file.lastModified },
                        );
                    }
                }
            }
            throw new Error('The image could not be reduced enough.');
        } finally {
            source.close();
        }
    };

    const showStatus = (form, message, role) => {
        let status = form.querySelector('[data-image-upload-status]');
        if (!status) {
            status = document.createElement('p');
            status.dataset.imageUploadStatus = '';
            status.className = 'site-message site-message--error';
            form.prepend(status);
        }
        status.setAttribute('role', role);
        status.setAttribute('aria-live', role === 'alert' ? 'assertive' : 'polite');
        status.textContent = message;
        return status;
    };

    const setInputFiles = (input, files) => {
        const transfer = new DataTransfer();
        files.forEach((file) => transfer.items.add(file));
        input.files = transfer.files;
    };

    document.addEventListener('submit', async (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) return;
        if (preparedForms.has(form)) {
            preparedForms.delete(form);
            return;
        }
        if (processingForms.has(form)) {
            event.preventDefault();
            return;
        }

        const inputs = [...form.querySelectorAll('input[type="file"]')];
        const entries = inputs.flatMap((input) => [...input.files].map((file) => ({ input, file })));
        const totalBytes = entries.reduce((total, entry) => total + entry.file.size, 0);
        if (totalBytes <= MAX_REQUEST_BYTES) return;

        const images = entries.filter((entry) => isImage(entry.file));
        if (!images.length) return;

        event.preventDefault();
        processingForms.add(form);
        const submitControls = [...form.querySelectorAll(
            'button[type="submit"], input[type="submit"], button:not([type])',
        )];
        const wasDisabled = submitControls.map((control) => control.disabled);
        submitControls.forEach((control) => { control.disabled = true; });
        form.setAttribute('aria-busy', 'true');
        const status = showStatus(
            form,
            document.body.dataset.imageUploadPreparing || 'Preparing images for upload…',
            'status',
        );

        try {
            const nonImageBytes = entries
                .filter((entry) => !isImage(entry.file))
                .reduce((total, entry) => total + entry.file.size, 0);
            const availableImageBytes = MAX_REQUEST_BYTES - nonImageBytes;
            const perImageBudget = Math.floor(availableImageBytes / images.length);
            if (perImageBudget <= 0) throw new Error('The selected files exceed the upload limit.');

            const replacements = new Map(inputs.map((input) => [input, [...input.files]]));
            for (const entry of images) {
                if (entry.file.size <= perImageBudget) continue;
                const compressed = await compressImage(entry.file, perImageBudget);
                const inputFiles = replacements.get(entry.input);
                inputFiles[inputFiles.indexOf(entry.file)] = compressed;
            }

            const compressedTotal = [...replacements.values()]
                .flat()
                .reduce((total, file) => total + file.size, 0);
            if (compressedTotal > MAX_REQUEST_BYTES) {
                throw new Error('The selected files exceed the upload limit.');
            }
            replacements.forEach((files, input) => {
                if (files.some((file, index) => file !== input.files[index])) {
                    setInputFiles(input, files);
                }
            });

            form.removeAttribute('aria-busy');
            status.remove();
            processingForms.delete(form);
            preparedForms.add(form);
            form.requestSubmit();
        } catch (error) {
            console.warn('Image upload preparation failed.', error);
            processingForms.delete(form);
            form.removeAttribute('aria-busy');
            submitControls.forEach((control, index) => {
                control.disabled = wasDisabled[index];
            });
            showStatus(
                form,
                document.body.dataset.imageUploadError
                    || 'Canopy could not prepare these images for upload. Try fewer images or another format.',
                'alert',
            );
            window.dispatchEvent(new CustomEvent('canopy:image-upload-failed', {
                detail: { form },
            }));
        }
    });
})();
