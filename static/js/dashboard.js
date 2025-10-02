document.addEventListener('DOMContentLoaded', () => {
    console.log('*** DASHBOARD JAVASCRIPT LOADED ***');
    let currentPage = 1;
    const perPage = 10;
    let sortColumn = 'Risk Number';
    let sortDirection = 'asc';

    // Chart initialization (replace with actual data from /api/risks)
    const chartOptions = {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
            legend: { position: 'top' },
            tooltip: { enabled: true }
        }
    };

    // Load real dashboard metrics from API
    function loadDashboardMetrics() {
        console.log('Loading dashboard metrics...');
        fetch('/api/dashboard/metrics')
            .then(response => {
                console.log('Dashboard metrics response:', response.status);
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                return response.json();
            })
            .then(data => {
                console.log('Dashboard metrics data:', data);
                
                // Update total risks
                const totalRiskElement = document.getElementById('totalRiskCount');
                const totalRiskTrendElement = document.getElementById('totalRiskTrend');
                if (totalRiskElement) totalRiskElement.textContent = data.total_risks.count;
                if (totalRiskTrendElement) totalRiskTrendElement.textContent = data.total_risks.trend;
                
                // Update high priority risks
                const highRiskElement = document.getElementById('highRiskCount');
                const highRiskTrendElement = document.getElementById('highRiskTrend');
                if (highRiskElement) highRiskElement.textContent = data.high_priority.count;
                if (highRiskTrendElement) highRiskTrendElement.textContent = data.high_priority.trend;
                
                // Update risk coverage
                const riskCoverageElement = document.getElementById('riskCoveragePercent');
                const riskCoverageTrendElement = document.getElementById('riskCoverageTrend');
                if (riskCoverageElement) riskCoverageElement.textContent = data.risk_coverage.percentage + '%';
                if (riskCoverageTrendElement) riskCoverageTrendElement.textContent = data.risk_coverage.trend;
                
                // Update overdue items
                const overdueElement = document.getElementById('overdueCount');
                const overdueTrendElement = document.getElementById('overdueTrend');
                if (overdueElement) overdueElement.textContent = data.overdue_items.count;
                if (overdueTrendElement) overdueTrendElement.textContent = data.overdue_items.trend;
                
                // Update last updated time
                const lastUpdatedElement = document.getElementById('lastUpdated');
                if (lastUpdatedElement) {
                    const now = new Date();
                    lastUpdatedElement.textContent = now.toLocaleTimeString();
                }
                
                console.log('Metrics updated successfully');
            })
            .catch(error => {
                console.error('Error loading dashboard metrics:', error);
                console.error('Metrics error details:', error.message);
                // Show error state
                const errorMsg = 'API Error';
                document.getElementById('totalRiskCount').textContent = errorMsg;
                document.getElementById('highRiskCount').textContent = errorMsg;
                document.getElementById('riskCoveragePercent').textContent = errorMsg;
                document.getElementById('overdueCount').textContent = errorMsg;
                
                // Also update trend elements
                document.getElementById('totalRiskTrend').textContent = error.message;
                document.getElementById('highRiskTrend').textContent = 'Check console for details';
                document.getElementById('riskCoverageTrend').textContent = 'API Error';
                document.getElementById('overdueTrend').textContent = 'API Error';
            });
    }

    // Fetch data for Impact vs Likelihood chart and metrics
    function loadDashboardData() {
        console.log('Loading dashboard data...');
        
        // Load metrics from API
        loadDashboardMetrics();
        
        // Impact vs Likelihood chart will be initialized from base.html
    }
    
    // Load dashboard data
    console.log('Starting dashboard initialization...');
    loadDashboardData();

    // Load risks with pagination and sorting
    function loadRisks(query = '', primaryOwner = '', secondaryOwner = '', page = 1, column = sortColumn, direction = sortDirection) {
        // Use the existing endpoint that works
        fetch('/api/all_risks_for_dashboard')
            .then(response => response.json())
            .then(allRisks => {
                // Apply client-side filtering since the endpoint doesn't support all the parameters
                let filteredRisks = allRisks;
                
                // Apply search filter
                if (query) {
                    filteredRisks = filteredRisks.filter(risk => 
                        Object.values(risk).some(value => 
                            value && value.toString().toLowerCase().includes(query.toLowerCase())
                        )
                    );
                }
                
                // Apply primary owner filter
                if (primaryOwner && primaryOwner !== 'all_risks') {
                    filteredRisks = filteredRisks.filter(risk => 
                        risk['Risk Owner'] === primaryOwner
                    );
                }
                
                // Apply secondary owner filter
                if (secondaryOwner) {
                    filteredRisks = filteredRisks.filter(risk => 
                        risk['Secondary Risk Owner'] === secondaryOwner
                    );
                }
                
                // Apply sorting
                if (column && sortDirection) {
                    filteredRisks.sort((a, b) => {
                        let aVal = a[column] || '';
                        let bVal = b[column] || '';
                        
                        // Handle numeric sorting for specific columns
                        if (['Impact', 'Likelihood', 'Inherent Exposure'].includes(column)) {
                            aVal = parseInt(aVal) || 0;
                            bVal = parseInt(bVal) || 0;
                        }
                        
                        if (sortDirection === 'asc') {
                            return aVal > bVal ? 1 : -1;
                        } else {
                            return aVal < bVal ? 1 : -1;
                        }
                    });
                }
                
                // Apply pagination
                const startIndex = (page - 1) * perPage;
                const endIndex = startIndex + perPage;
                const paginatedRisks = filteredRisks.slice(startIndex, endIndex);
                
                const tbody = document.getElementById('riskTableBody');
                tbody.innerHTML = '';
                if (paginatedRisks.length === 0) {
                    tbody.innerHTML = '<tr><td colspan="100%" class="px-6 py-4 text-center text-gray-500">No risks found.</td></tr>';
                    return;
                }
                paginatedRisks.forEach(risk => {
                    const tr = document.createElement('tr');
                    tr.className = 'hover:bg-gray-50 transition-all duration-200';
                    
                    // Get selected columns from header
                    const headerCells = document.querySelectorAll('#riskTableHeaderRow th');
                    const selectedColumns = Array.from(headerCells).slice(0, -1).map(th => 
                        th.dataset.column || th.textContent.trim()
                    );
                    
                    // Generate table cells based on selected columns
                    let cellsHtml = '';
                    selectedColumns.forEach(col => {
                        if (col === 'Progress') {
                            const progress = calculateRiskProgress(risk);
                            const progressBarHtml = createProgressBar(progress);
                            cellsHtml += `<td class="px-6 py-4 text-sm">${progressBarHtml}</td>`;
                        } else {
                            cellsHtml += `<td class="px-6 py-4 text-sm text-gray-700">${risk[col] || ''}</td>`;
                        }
                    });
                    
                    tr.innerHTML = `
                        ${cellsHtml}
                        <td class="px-6 py-4 text-sm">
                            <a href="/risk/edit/${risk.id}" class="text-blue-600 hover:underline">Edit</a>
                            {% if current_user.role in ['ADMINISTRATOR', 'EDITOR'] %}
                            | <a href="#" class="text-red-600 hover:underline" onclick="confirmDelete(${risk.id})">Delete</a>
                            {% endif %}
                        </td>`;
                    tbody.appendChild(tr);
                });
                
                // Update table info
                updateTableInfo(filteredRisks.length, allRisks.length, page, perPage);
                
                // Show action buttons once data is loaded
                document.getElementById('actionButtonsContainer').style.display = 'flex';
                
                // Update pagination info with correct data
                const totalPages = Math.ceil(filteredRisks.length / perPage);
                document.getElementById('pageInfo').textContent = `Page ${page} of ${totalPages}`;
                document.getElementById('prevPage').disabled = page === 1;
                document.getElementById('nextPage').disabled = page === totalPages;
            })
            .catch(error => console.error('Error loading risks:', error));
    }

    // Populate owner dropdowns
    fetch('/api/risk_owners')
        .then(response => response.json())
        .then(owners => {
            const primarySelect = document.getElementById('primaryOwnerSelect');
            const secondarySelect = document.getElementById('secondaryOwnerSelect');
            owners.forEach(owner => {
                primarySelect.innerHTML += `<option value="${owner}">${owner}</option>`;
                secondarySelect.innerHTML += `<option value="${owner}">${owner}</option>`;
            });
        });

    // Populate column selection modal
    fetch('/api/all_risks')
        .then(response => response.json())
        .then(data => {
            const columns = data.length > 0 ? Object.keys(data[0]) : [];
            const modal = document.getElementById('modalColumnCheckboxes');
            modal.innerHTML = '';
            columns.forEach(col => {
                modal.innerHTML += `
                    <label class="flex items-center text-gray-700">
                        <input type="checkbox" value="${col}" class="mr-2 h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300 rounded" checked> ${col}
                    </label>`;
            });
            // Add Progress column to the available columns
            modal.innerHTML += `
                <label class="flex items-center text-gray-700">
                    <input type="checkbox" value="Progress" class="mr-2 h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300 rounded" checked> Progress
                </label>`;
            
            // Apply column selection
            document.getElementById('applyColumnSelectionBtn').addEventListener('click', () => {
                const selectedColumns = Array.from(modal.querySelectorAll('input:checked')).map(input => input.value);
                const headerRow = document.getElementById('riskTableHeaderRow');
                headerRow.innerHTML = selectedColumns.map(col => `
                    <th class="px-6 py-3 ${col === 'Progress' ? '' : 'cursor-pointer'}" ${col === 'Progress' ? '' : `data-column="${col}"`}>
                        ${col} ${col === 'Progress' ? '' : `<span class="sort-icon">${sortColumn === col ? (sortDirection === 'asc' ? '↑' : '↓') : ''}</span>`}
                    </th>`).join('') + `<th class="px-6 py-3">Actions</th>`;
                
                // Add sorting event listeners (exclude Progress column from sorting)
                document.querySelectorAll('#riskTableHeaderRow th[data-column]').forEach(th => {
                    th.addEventListener('click', () => {
                        const column = th.dataset.column;
                        sortDirection = sortColumn === column && sortDirection === 'asc' ? 'desc' : 'asc';
                        sortColumn = column;
                        loadRisks(
                            document.getElementById('riskSearch').value,
                            document.getElementById('primaryOwnerSelect').value,
                            document.getElementById('secondaryOwnerSelect').value,
                            currentPage,
                            sortColumn,
                            sortDirection
                        );
                        document.querySelectorAll('.sort-icon').forEach(icon => icon.textContent = '');
                        th.querySelector('.sort-icon').textContent = sortDirection === 'asc' ? '↑' : '↓';
                    });
                });
                loadRisks();
                bootstrap.Modal.getInstance(document.getElementById('columnSelectionModal')).hide();
            });
        });

    // Event listeners
    document.getElementById('primaryOwnerSelect').addEventListener('change', (e) => {
        currentPage = 1;
        loadRisks(document.getElementById('riskSearch').value, e.target.value, document.getElementById('secondaryOwnerSelect').value);
    });
    document.getElementById('secondaryOwnerSelect').addEventListener('change', (e) => {
        currentPage = 1;
        loadRisks(document.getElementById('riskSearch').value, document.getElementById('primaryOwnerSelect').value, e.target.value);
    });
    document.getElementById('riskSearch').addEventListener('input', (e) => {
        currentPage = 1;
        loadRisks(e.target.value, document.getElementById('primaryOwnerSelect').value, document.getElementById('secondaryOwnerSelect').value);
    });
    document.getElementById('prevPage').addEventListener('click', () => {
        if (currentPage > 1) {
            currentPage--;
            loadRisks(document.getElementById('riskSearch').value, document.getElementById('primaryOwnerSelect').value, document.getElementById('secondaryOwnerSelect').value, currentPage);
        }
    });
    document.getElementById('nextPage').addEventListener('click', () => {
        currentPage++;
        loadRisks(document.getElementById('riskSearch').value, document.getElementById('primaryOwnerSelect').value, document.getElementById('secondaryOwnerSelect').value, currentPage);
    });
    document.getElementById('exportPdfButton').addEventListener('click', () => {
        exportToPDF();
    });
    
    document.getElementById('exportExcelButton').addEventListener('click', () => {
        exportToExcel();
    });

    function confirmDelete(riskId) {
        const modal = new bootstrap.Modal(document.getElementById('confirmDeleteModal'));
        modal.show();
        document.getElementById('confirmDeleteBtn').onclick = () => {
            fetch(`/api/risk/${riskId}/delete`, { method: 'POST' })
                .then(() => {
                    modal.hide();
                    loadRisks();
                })
                .catch(error => console.error('Error deleting risk:', error));
        };
    }

    // Calculate risk progress based on various factors
    function calculateRiskProgress(risk) {
        let progress = 0;
        let totalFactors = 0;

        // Factor 1: Risk identification (always present if risk exists)
        progress += 20;
        totalFactors++;

        // Factor 2: Risk assessment (Impact and Likelihood)
        if (risk['Impact'] && risk['Likelihood']) {
            progress += 20;
        }
        totalFactors++;

        // Factor 3: Control effectiveness assessment
        if (risk['Control Effectiveness: How effective is the control in addressi']) {
            progress += 20;
        }
        totalFactors++;

        // Factor 4: Action owner assignment
        if (risk['Action Owner']) {
            progress += 20;
        }
        totalFactors++;

        // Factor 5: Status completion
        const status = risk['Status'] || '';
        if (status.toLowerCase().includes('complete') || status.toLowerCase().includes('closed')) {
            progress += 20;
        } else if (status.toLowerCase().includes('progress') || status.toLowerCase().includes('ongoing')) {
            progress += 10;
        } else if (status) {
            progress += 5;
        }
        totalFactors++;

        return Math.min(progress, 100);
    }

    // Create progress bar HTML with percentage text
    function createProgressBar(percentage) {
        const progressColor = getProgressColor(percentage);
        return `
            <div class="w-full bg-gray-200 rounded-full h-6 relative">
                <div class="bg-${progressColor} h-6 rounded-full transition-all duration-300 ease-in-out flex items-center justify-center" style="width: ${percentage}%">
                </div>
                ${percentage < 50 ? `<span class="absolute inset-0 flex items-center justify-center text-xs font-semibold text-gray-700">${percentage}%</span>` : ''}
            </div>
        `;
    }

    // Get progress bar color based on percentage
    function getProgressColor(percentage) {
        if (percentage >= 80) return 'green-500';
        if (percentage >= 60) return 'blue-500';
        if (percentage >= 40) return 'yellow-500';
        if (percentage >= 20) return 'orange-500';
        return 'red-500';
    }

    // PDF Export Function
    async function exportToPDF() {
        try {
            // Show loading indicator
            const exportBtn = document.getElementById('exportPdfButton');
            const originalText = exportBtn.textContent;
            exportBtn.textContent = 'Generating PDF...';
            exportBtn.disabled = true;

            // Check if jsPDF is available
            if (!window.jspdf || !window.jspdf.jsPDF) {
                alert('PDF library is still loading. Please wait a moment and try again.');
                exportBtn.textContent = originalText;
                exportBtn.disabled = false;
                return;
            }
            
            const { jsPDF } = window.jspdf;
            const doc = new jsPDF('l', 'mm', 'a4'); // landscape orientation
            
            // Get current filter values safely
            const searchValue = document.getElementById('riskSearch')?.value || '';
            const primaryOwnerValue = document.getElementById('primaryOwnerSelect')?.value || '';
            const secondaryOwnerValue = document.getElementById('secondaryOwnerSelect')?.value || '';
            
            // Get all risk data using the correct endpoint
            const response = await fetch('/api/all_risks_for_dashboard');
            const data = await response.json();

            // Handle the response format - data is directly an array
            const risks = Array.isArray(data) ? data : (data.risks || []);
            
            console.log('PDF Export - Risk data:', risks.length, 'risks found');

            // PDF Configuration
            const pageWidth = doc.internal.pageSize.getWidth();
            const pageHeight = doc.internal.pageSize.getHeight();
            const margin = 20;
            let yPosition = margin;

            // Header
            doc.setFontSize(20);
            doc.setFont('helvetica', 'bold');
            doc.text('Enterprise Risk Management Report', margin, yPosition);
            yPosition += 10;

            // Date and summary
            doc.setFontSize(12);
            doc.setFont('helvetica', 'normal');
            doc.text(`Generated on: ${new Date().toLocaleDateString()}`, margin, yPosition);
            yPosition += 6;
            doc.text(`Total Risks: ${risks.length}`, margin, yPosition);
            yPosition += 15;

            // Get selected columns from the table, with fallback to default columns
            let selectedColumns = [];
            const headerRow = document.getElementById('riskTableHeaderRow');
            if (headerRow) {
                selectedColumns = Array.from(headerRow.querySelectorAll('th[data-column]')).map(th => th.dataset.column);
            }
            
            if (selectedColumns.length === 0) {
                // Default columns if none selected or table not found
                selectedColumns = ['Risk Number', 'Risk Title', 'Primary Risk Owner', 'Inherent Rating', 'Residual Priority', 'Due Date'];
            }

            // Table setup
            const colWidth = (pageWidth - 2 * margin) / selectedColumns.length;
            const rowHeight = 8;

            // Table header
            doc.setFontSize(10);
            doc.setFont('helvetica', 'bold');
            doc.setFillColor(240, 240, 240);
            doc.rect(margin, yPosition, pageWidth - 2 * margin, rowHeight, 'F');
            
            selectedColumns.forEach((col, index) => {
                const xPos = margin + (index * colWidth);
                doc.text(col, xPos + 2, yPosition + 5);
            });
            yPosition += rowHeight;

            // Table rows
            doc.setFont('helvetica', 'normal');
            risks.forEach((risk, rowIndex) => {
                // Check if we need a new page
                if (yPosition + rowHeight > pageHeight - margin) {
                    doc.addPage();
                    yPosition = margin;
                    
                    // Repeat header on new page
                    doc.setFont('helvetica', 'bold');
                    doc.setFillColor(240, 240, 240);
                    doc.rect(margin, yPosition, pageWidth - 2 * margin, rowHeight, 'F');
                    selectedColumns.forEach((col, index) => {
                        const xPos = margin + (index * colWidth);
                        doc.text(col, xPos + 2, yPosition + 5);
                    });
                    yPosition += rowHeight;
                    doc.setFont('helvetica', 'normal');
                }

                // Alternate row colors
                if (rowIndex % 2 === 0) {
                    doc.setFillColor(250, 250, 250);
                    doc.rect(margin, yPosition, pageWidth - 2 * margin, rowHeight, 'F');
                }

                // Row data
                selectedColumns.forEach((col, index) => {
                    const xPos = margin + (index * colWidth);
                    let cellValue = risk[col] || '';
                    
                    // Handle different data types safely
                    if (cellValue === null || cellValue === undefined) {
                        cellValue = '';
                    } else if (typeof cellValue === 'object') {
                        cellValue = JSON.stringify(cellValue);
                    }
                    
                    // Truncate long text to fit in cell
                    const cellText = cellValue.toString();
                    if (cellText.length > 25) {
                        cellValue = cellText.substring(0, 22) + '...';
                    } else {
                        cellValue = cellText;
                    }
                    
                    doc.text(cellValue, xPos + 2, yPosition + 5);
                });
                yPosition += rowHeight;
            });

            // Add chart data summary on a new page
            doc.addPage();
            yPosition = margin;

            doc.setFontSize(16);
            doc.setFont('helvetica', 'bold');
            doc.text('Risk Analysis Summary', margin, yPosition);
            yPosition += 15;

            // Get chart data for summary
            const chartResponse = await fetch('/api/chart_data/inherent_residual');
            const chartData = await chartResponse.json();

            // Inherent Rating Summary
            doc.setFontSize(14);
            doc.text('Inherent Rating Distribution:', margin, yPosition);
            yPosition += 10;

            const inherentRatingCounts = {};
            chartData.forEach(item => {
                const rating = item.inherent_rating;
                if (rating && ['Low', 'Medium', 'High', 'Extreme'].includes(rating)) {
                    inherentRatingCounts[rating] = (inherentRatingCounts[rating] || 0) + item.count;
                }
            });

            doc.setFontSize(12);
            doc.setFont('helvetica', 'normal');
            Object.entries(inherentRatingCounts).forEach(([rating, count]) => {
                doc.text(`• ${rating}: ${count} risks`, margin + 10, yPosition);
                yPosition += 6;
            });

            yPosition += 10;

            // Residual Priority Summary
            doc.setFontSize(14);
            doc.setFont('helvetica', 'bold');
            doc.text('Residual Priority Distribution:', margin, yPosition);
            yPosition += 10;

            const residualPriorityCounts = {};
            chartData.forEach(item => {
                const priority = item.residual_exposure;
                if (priority && priority.startsWith('Priority')) {
                    residualPriorityCounts[priority] = (residualPriorityCounts[priority] || 0) + item.count;
                }
            });

            doc.setFontSize(12);
            doc.setFont('helvetica', 'normal');
            Object.entries(residualPriorityCounts).forEach(([priority, count]) => {
                doc.text(`• ${priority}: ${count} risks`, margin + 10, yPosition);
                yPosition += 6;
            });

            // Footer on each page
            const pageCount = doc.internal.getNumberOfPages();
            for (let i = 1; i <= pageCount; i++) {
                doc.setPage(i);
                doc.setFontSize(8);
                doc.setFont('helvetica', 'normal');
                doc.text(`Page ${i} of ${pageCount}`, pageWidth - margin - 20, pageHeight - 10);
                doc.text('Enterprise Risk Management System', margin, pageHeight - 10);
            }

            // Save the PDF
            const fileName = `Risk_Report_${new Date().toISOString().split('T')[0]}.pdf`;
            doc.save(fileName);

            // Show success message
            if (window.showCustomMessage) {
                window.showCustomMessage('PDF report generated successfully!', 'success');
            }

        } catch (error) {
            console.error('Error generating PDF:', error);
            console.error('Error details:', error.message, error.stack);
            
            let errorMessage = 'Failed to generate PDF report. ';
            if (error.message.includes('jsPDF')) {
                errorMessage += 'jsPDF library not loaded properly.';
            } else if (error.message.includes('fetch')) {
                errorMessage += 'Unable to fetch risk data.';
            } else {
                errorMessage += `Error: ${error.message}`;
            }
            
            if (window.showCustomMessage) {
                window.showCustomMessage(errorMessage, 'danger');
            } else {
                alert(errorMessage);
            }
        } finally {
            // Reset button
            const exportBtn = document.getElementById('exportPdfButton');
            if (exportBtn) {
                exportBtn.textContent = 'Export PDF';
                exportBtn.disabled = false;
            }
        }
    }

    // Make exportToPDF available globally
    window.exportToPDF = exportToPDF;
    
    // Excel Export Function
    async function exportToExcel() {
        try {
            // Show loading indicator
            const exportBtn = document.getElementById('exportExcelButton');
            const originalText = exportBtn.textContent;
            exportBtn.textContent = 'Generating Excel...';
            exportBtn.disabled = true;
            
            // Call the Excel export API endpoint
            const response = await fetch('/api/export/excel', {
                method: 'GET',
                headers: {
                    'Accept': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                }
            });
            
            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.error || 'Export failed');
            }
            
            // Get the filename from response headers
            const contentDisposition = response.headers.get('Content-Disposition');
            let filename = 'Risk_Register_Export.xlsx';
            if (contentDisposition) {
                const filenameMatch = contentDisposition.match(/filename="(.+)"/;
                if (filenameMatch) {
                    filename = filenameMatch[1];
                }
            }
            
            // Create blob and download
            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.style.display = 'none';
            a.href = url;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(url);
            document.body.removeChild(a);
            
            // Show success message
            if (window.showCustomMessage) {
                window.showCustomMessage('Excel report generated and downloaded successfully!', 'success');
            }
            
        } catch (error) {
            console.error('Error exporting to Excel:', error);
            
            if (window.showCustomMessage) {
                window.showCustomMessage(`Failed to export Excel file: ${error.message}`, 'danger');
            } else {
                alert(`Failed to export Excel file: ${error.message}`);
            }
        } finally {
            // Reset button
            const exportBtn = document.getElementById('exportExcelButton');
            if (exportBtn) {
                exportBtn.textContent = 'Export Excel';
                exportBtn.disabled = false;
            }
        }
    }
    
    // Make exportToExcel available globally
    window.exportToExcel = exportToExcel;

    // Impact vs Likelihood chart is now handled in base.html

    // Sidebar Toggle Functionality
    function initializeSidebarToggle() {
        const sidebar = document.getElementById('sidebar');
        const sidebarToggle = document.getElementById('sidebarToggle');
        const sidebarToggleMobile = document.getElementById('sidebarToggleMobile');
        
        let sidebarCollapsed = false;
        
        function toggleSidebar() {
            sidebarCollapsed = !sidebarCollapsed;
            
            if (sidebarCollapsed) {
                // Collapse sidebar
                sidebar.classList.remove('w-64');
                sidebar.classList.add('w-16');
                
                // Hide text and show only icons
                const navTexts = sidebar.querySelectorAll('.flex-1, .text-lg, .text-xs:not(.tracking-wider)');
                const navLabels = sidebar.querySelectorAll('.text-xs.font-semibold.text-gray-400');
                const userDetails = sidebar.querySelector('.flex-1 p');
                
                navTexts.forEach(el => el.style.display = 'none');
                navLabels.forEach(el => el.style.display = 'none');
                if (userDetails) userDetails.style.display = 'none';
                
                // Update toggle icon
                if (sidebarToggle) {
                    sidebarToggle.innerHTML = `
                        <svg class="w-5 h-5 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7"></path>
                        </svg>
                    `;
                }
            } else {
                // Expand sidebar
                sidebar.classList.remove('w-16');
                sidebar.classList.add('w-64');
                
                // Show text and icons
                const navTexts = sidebar.querySelectorAll('.flex-1, .text-lg, .text-xs:not(.tracking-wider)');
                const navLabels = sidebar.querySelectorAll('.text-xs.font-semibold.text-gray-400');
                const userDetails = sidebar.querySelector('.flex-1 p');
                
                navTexts.forEach(el => el.style.display = '');
                navLabels.forEach(el => el.style.display = '');
                if (userDetails) userDetails.style.display = '';
                
                // Update toggle icon
                if (sidebarToggle) {
                    sidebarToggle.innerHTML = `
                        <svg class="w-5 h-5 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16"></path>
                        </svg>
                    `;
                }
            }
        }
        
        // Add event listeners
        if (sidebarToggle) {
            sidebarToggle.addEventListener('click', toggleSidebar);
        }
        
        if (sidebarToggleMobile) {
            sidebarToggleMobile.addEventListener('click', function() {
                // For mobile, just hide/show the sidebar
                if (sidebar.classList.contains('-translate-x-full')) {
                    sidebar.classList.remove('-translate-x-full');
                } else {
                    sidebar.classList.add('-translate-x-full');
                }
            });
        }
    }
    
    // Initialize sidebar toggle
    initializeSidebarToggle();
    
    // Initialize export button event listeners
    function initializeExportButtons() {
        const pdfButton = document.getElementById('exportPdfButton');
        const excelButton = document.getElementById('exportExcelButton');
        
        if (pdfButton) {
            pdfButton.addEventListener('click', function() {
                if (window.exportToPDF) {
                    window.exportToPDF();
                } else {
                    console.error('PDF export function not available');
                }
            });
        }
        
        if (excelButton) {
            excelButton.addEventListener('click', function() {
                if (window.exportToExcel) {
                    window.exportToExcel();
                } else {
                    console.error('Excel export function not available');
                }
            });
        }
    }
    
    // Initialize export buttons
    initializeExportButtons();
    
    // Initialize default sorting event listeners
    function initializeDefaultSorting() {
        document.querySelectorAll('#riskTableHeaderRow th[data-column]').forEach(th => {
            th.addEventListener('click', () => {
                const column = th.dataset.column;
                sortDirection = sortColumn === column && sortDirection === 'asc' ? 'desc' : 'asc';
                sortColumn = column;
                loadRisks(
                    document.getElementById('riskSearch')?.value || '',
                    document.getElementById('primaryOwnerSelect')?.value || 'all_risks',
                    document.getElementById('secondaryOwnerSelect')?.value || '',
                    currentPage,
                    sortColumn,
                    sortDirection
                );
                // Update sort indicators
                document.querySelectorAll('.sort-icon').forEach(icon => icon.textContent = '');
                th.querySelector('.sort-icon').textContent = sortDirection === 'asc' ? '↑' : '↓';
            });
        });
    }
    
    // Initialize default sorting
    initializeDefaultSorting();
    
    // Initial load - show all risks by default
    loadRisks('', 'all_risks', '', 1); // Load all risks by default
});
