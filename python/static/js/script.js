document.addEventListener('DOMContentLoaded', () => {
    const vehicleButton = document.getElementById('open-vehicle-gate');
    const pedestrianButton = document.getElementById('open-pedestrian-gate');
    const statusMessage = document.getElementById('status-message');
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';

    const setStatus = (message, type = '') => {
        statusMessage.textContent = message;
        statusMessage.className = 'status-message'; // Reset class
        if (type) {
            statusMessage.classList.add(type);
        }
    };

    const handleGateRequest = async (gateType) => {
        const endpoint = `/api/gate/${gateType}/open`;
        const button = gateType === 'vehicle' ? vehicleButton : pedestrianButton;

        // Disable button to prevent multiple clicks
        button.disabled = true;
        setStatus(`Enviando comando para portão de ${gateType === 'vehicle' ? 'veículos' : 'pedestres'}...`);

        try {
            const response = await fetch(endpoint, {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'X-CSRF-Token': csrfToken },
            });

            const result = await response.json();

            if (response.ok) {
                setStatus(result.message || 'Operação concluída com sucesso!', 'success');
            } else {
                throw new Error(result.message || 'Ocorreu um erro desconhecido.');
            }
        } catch (error) {
            console.error(`Error opening ${gateType} gate:`, error);
            setStatus(`Erro: ${error.message}`, 'error');
        } finally {
            // Re-enable button after 3 seconds
            setTimeout(() => {
                button.disabled = false;
                setStatus('Pronto para receber comandos.');
            }, 3000);
        }
    };

    vehicleButton.addEventListener('click', () => handleGateRequest('vehicle'));
    pedestrianButton.addEventListener('click', () => handleGateRequest('pedestrian'));
});
