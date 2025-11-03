// Main JavaScript functionality
document.addEventListener('DOMContentLoaded', function() {
    // Initialize tooltips
    var tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'))
    var tooltipList = tooltipTriggerList.map(function (tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl)
    });

    // Auto-hide alerts after 5 seconds
    setTimeout(function() {
        var alerts = document.querySelectorAll('.alert');
        alerts.forEach(function(alert) {
            var bsAlert = new bootstrap.Alert(alert);
            bsAlert.close();
        });
    }, 5000);

    // Dynamic service form handling
    const serviceForm = document.getElementById('service-form');
    if (serviceForm) {
        let serviceCount = 1;
        
        document.getElementById('add-service').addEventListener('click', function() {
            serviceCount++;
            const newService = `
                <div class="service-item row mb-3">
                    <div class="col-md-4">
                        <select name="services[]" class="form-control service-select">
                            <option value="">Custom Service</option>
                            ${document.querySelector('.service-select').innerHTML}
                        </select>
                    </div>
                    <div class="col-md-4">
                        <input type="text" name="custom_services[]" class="form-control" placeholder="Service Description">
                    </div>
                    <div class="col-md-2">
                        <input type="number" name="quantities[]" class="form-control" value="1" min="1">
                    </div>
                    <div class="col-md-2">
                        <input type="number" name="prices[]" class="form-control price-input" placeholder="Price" step="0.01" min="0" required>
                    </div>
                </div>
            `;
            document.getElementById('services-container').insertAdjacentHTML('beforeend', newService);
        });

        // Update custom service field based on selection
        document.addEventListener('change', function(e) {
            if (e.target.classList.contains('service-select')) {
                const serviceItem = e.target.closest('.service-item');
                const customField = serviceItem.querySelector('input[name="custom_services[]"]');
                const priceField = serviceItem.querySelector('input[name="prices[]"]');
                
                if (e.target.value) {
                    // Fetch service price via AJAX
                    fetch(`/api/service/${e.target.value}/price`)
                        .then(response => response.json())
                        .then(data => {
                            if (data.price) {
                                priceField.value = data.price;
                                calculateTotals();
                            }
                        });
                    customField.disabled = true;
                    customField.placeholder = 'Auto-filled from service';
                } else {
                    customField.disabled = false;
                    customField.placeholder = 'Service Description';
                }
            }
        });
    }

    // Search functionality
    const searchInput = document.getElementById('search-input');
    if (searchInput) {
        let searchTimeout;
        searchInput.addEventListener('input', function() {
            clearTimeout(searchTimeout);
            searchTimeout = setTimeout(() => {
                if (this.value.length >= 2) {
                    window.location.href = `/search?q=${encodeURIComponent(this.value)}`;
                }
            }, 500);
        });
    }

    // Currency formatting
    function formatCurrency(amount) {
        return 'R' + parseFloat(amount).toLocaleString('en-ZA', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    }

    // Update all currency elements
    document.querySelectorAll('[data-currency]').forEach(element => {
        const amount = element.getAttribute('data-currency');
        element.textContent = formatCurrency(amount);
    });

    // Print functionality
    document.querySelectorAll('.print-btn').forEach(button => {
        button.addEventListener('click', function() {
            window.print();
        });
    });

    // Confirm deletions
    document.querySelectorAll('.confirm-delete').forEach(button => {
        button.addEventListener('click', function(e) {
            if (!confirm('Are you sure you want to delete this item? This action cannot be undone.')) {
                e.preventDefault();
            }
        });
    });

    // Real-time clock
    function updateClock() {
        const now = new Date();
        const clockElement = document.getElementById('live-clock');
        if (clockElement) {
            clockElement.textContent = now.toLocaleString('en-ZA', {
                weekday: 'long',
                year: 'numeric',
                month: 'long',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit'
            });
        }
    }
    setInterval(updateClock, 1000);
    updateClock();

    // Auto-calculate invoice totals
    const discountInput = document.getElementById('discount');
    const taxInput = document.getElementById('tax_rate');
    const totalElement = document.getElementById('total-amount');
    
    if (discountInput && taxInput && totalElement) {
        function calculateFinalAmount() {
            const total = parseFloat(totalElement.getAttribute('data-total')) || 0;
            const discount = parseFloat(discountInput.value) || 0;
            const taxRate = parseFloat(taxInput.value) || 0;
            
            const taxAmount = (total - discount) * (taxRate / 100);
            const finalAmount = total - discount + taxAmount;
            
            document.getElementById('tax-amount').textContent = formatCurrency(taxAmount);
            document.getElementById('final-amount').textContent = formatCurrency(finalAmount);
        }
        
        discountInput.addEventListener('input', calculateFinalAmount);
        taxInput.addEventListener('input', calculateFinalAmount);
        calculateFinalAmount();
    }

    // Calculate quote totals
    function calculateTotals() {
        let subtotal = 0;
        
        document.querySelectorAll('.service-item').forEach(item => {
            const quantity = parseInt(item.querySelector('input[name="quantities[]"]').value) || 1;
            const price = parseFloat(item.querySelector('input[name="prices[]"]').value) || 0;
            subtotal += quantity * price;
        });
        
        const tax = subtotal * 0.15; // 15% VAT
        const total = subtotal + tax;
        
        if (document.getElementById('subtotal')) {
            document.getElementById('subtotal').textContent = formatCurrency(subtotal);
            document.getElementById('tax-amount').textContent = formatCurrency(tax);
            document.getElementById('total-amount').textContent = formatCurrency(total);
        }
    }

    // Event listeners for price changes in quote form
    document.addEventListener('input', function(e) {
        if (e.target.classList.contains('price-input') || 
            e.target.name === 'quantities[]') {
            calculateTotals();
        }
    });

    // Auto-fill price when service is selected in quote form
    document.addEventListener('change', function(e) {
        if (e.target.classList.contains('service-select')) {
            const selectedOption = e.target.options[e.target.selectedIndex];
            const price = selectedOption.getAttribute('data-price');
            const priceInput = e.target.closest('.service-item').querySelector('input[name="prices[]"]');
            
            if (price && priceInput) {
                priceInput.value = price;
                calculateTotals();
            }
        }
    });

    // Mobile sidebar toggle
    const sidebarToggle = document.getElementById('sidebarToggle');
    if (sidebarToggle) {
        sidebarToggle.addEventListener('click', function() {
            document.querySelector('.sidebar').classList.toggle('show');
        });
    }

    // Form validation enhancements
    const forms = document.querySelectorAll('form');
    forms.forEach(form => {
        form.addEventListener('submit', function(e) {
            const requiredFields = form.querySelectorAll('[required]');
            let valid = true;
            
            requiredFields.forEach(field => {
                if (!field.value.trim()) {
                    valid = false;
                    field.classList.add('is-invalid');
                } else {
                    field.classList.remove('is-invalid');
                }
            });
            
            if (!valid) {
                e.preventDefault();
                alert('Please fill in all required fields.');
            }
        });
    });

    // Auto-format currency inputs
    const currencyInputs = document.querySelectorAll('input[type="number"][step="0.01"]');
    currencyInputs.forEach(input => {
        input.addEventListener('blur', function() {
            if (this.value) {
                this.value = parseFloat(this.value).toFixed(2);
            }
        });
    });

    // Loading states for buttons
    document.querySelectorAll('form').forEach(form => {
        form.addEventListener('submit', function() {
            const submitBtn = this.querySelector('button[type="submit"]');
            if (submitBtn) {
                submitBtn.innerHTML = '<i class="fas fa-spinner fa-spin me-2"></i> Processing...';
                submitBtn.disabled = true;
            }
        });
    });
});

// PWA functionality
if ('serviceWorker' in navigator) {
    window.addEventListener('load', function() {
        navigator.serviceWorker.register('/sw.js')
            .then(function(registration) {
                console.log('ServiceWorker registration successful');
            })
            .catch(function(error) {
                console.log('ServiceWorker registration failed: ', error);
            });
    });
}

// Export functions for global use
window.formatCurrency = function(amount) {
    return 'R' + parseFloat(amount).toLocaleString('en-ZA', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
};